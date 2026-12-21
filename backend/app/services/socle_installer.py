"""Safe, additive installer for the versioned DocuMind business-socle catalogue.

Only resources with an unambiguous representation in the current manifests are
provisioned. Metadata property keys and workflow step labels are retained as
pending configuration rather than guessed into unsafe field types or assignees.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import Conflict, ValidationFailed
from app.models import (
    DocumentType,
    Group,
    MetadataDataType,
    MetadataDefinition,
    ObjectType,
    Role,
    ServiceResourceShare,
    SocleInstallation,
    SocleInstallationItem,
    TenantService,
)
from app.models.catalog import InstallationStatus

CATALOG = Path(__file__).resolve().parents[1] / "catalog" / "manifests"


def load_manifest(code: str) -> tuple[dict[str, Any], str]:
    if not code.replace("-", "").isalnum():
        raise ValidationFailed("Invalid socle code", code="invalid_socle")
    path = CATALOG / code / "v1.json"
    if not path.is_file():
        raise ValidationFailed("Socle not found in the versioned catalogue", code="socle_not_found")
    raw = path.read_bytes()
    try:
        manifest = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValidationFailed("Socle manifest is invalid JSON", code="invalid_manifest") from exc
    if manifest.get("id") != code or not manifest.get("version"):
        raise ValidationFailed("Socle manifest identity/version is invalid", code="invalid_manifest")
    return manifest, hashlib.sha256(raw).hexdigest()


def _configured_fields(item: dict[str, Any]) -> list[dict[str, Any]] | None:
    properties = item.get("properties", [])
    definitions = item.get("field_definitions", {})
    if not properties or not isinstance(definitions, dict) or set(properties) != set(definitions):
        return None
    result = []
    for position, technical_name in enumerate(properties):
        definition = definitions[technical_name]
        if not isinstance(definition, dict):
            return None
        try:
            data_type = MetadataDataType(definition["data_type"])
        except (KeyError, ValueError):
            return None
        allowed_values = definition.get("allowed_values")
        if data_type in (MetadataDataType.dropdown, MetadataDataType.multi_select) and not allowed_values:
            return None
        result.append({
            "technical_name": technical_name,
            "display_name": definition.get("display_name") or technical_name.replace("_", " ").title(),
            "description": definition.get("description"),
            "data_type": data_type,
            "required": bool(definition.get("required", False)),
            "default_value": definition.get("default_value"),
            "validation_rules": definition.get("validation_rules", {}),
            "allowed_values": allowed_values,
            "searchable": bool(definition.get("searchable", True)),
            "visible": bool(definition.get("visible", True)),
            "ai_extraction_enabled": bool(definition.get("ai_extraction_enabled", True)),
            "extraction_prompt": definition.get("extraction_prompt"),
            "sensitive": bool(definition.get("sensitive", False)),
            "requires_human_validation": bool(definition.get("requires_human_validation", False)),
            "position": position,
        })
    return result


def _existing(db: Session, model, tenant_id, code: str):
    return db.scalar(select(model).where(model.tenant_id == tenant_id, model.code == code))


def preview(db: Session, tenant_id, service_id, code: str) -> dict[str, Any]:
    manifest, digest = load_manifest(code)
    service = db.scalar(select(TenantService).where(
        TenantService.id == service_id, TenantService.tenant_id == tenant_id, TenantService.is_active.is_(True)))
    if service is None:
        raise ValidationFailed("Target service is not active in this tenant", code="invalid_service")
    deps = []
    for dependency in manifest.get("dependencies", []):
        dep_code = dependency.split("@", 1)[0]
        # A base socle installed in another service of the tenant also counts: its resources are shared with
        # this service (see sector_service), since reference codes are unique per organisation.
        installed = db.scalar(select(SocleInstallation.id).where(
            SocleInstallation.tenant_id == tenant_id, SocleInstallation.socle_code == dep_code,
            SocleInstallation.status.in_([InstallationStatus.completed, InstallationStatus.completed_with_warnings])
        ).limit(1))
        deps.append({"code": dep_code, "installed": installed is not None})
    actions = []
    for item in manifest.get("roles", []):
        existing = _existing(db, Role, tenant_id, item["code"])
        actions.append({"kind": "role", "code": item["code"],
                        "action": "reuse" if existing and existing.name == item["label"] else
                                  "conflict" if existing else "create"})
    for name in manifest.get("groups", []):
        existing = db.scalar(select(Group).where(Group.tenant_id == tenant_id, Group.name == name))
        actions.append({"kind": "group", "code": name,
                        "action": "reuse" if existing else "create"})
    for kind, model, key in (("document_type", DocumentType, "document_types"),
                             ("object_type", ObjectType, "object_types")):
        for item in manifest.get(key, []):
            existing = _existing(db, model, tenant_id, item["code"])
            shared = existing is not None and existing.service_id not in (None, service_id) and db.scalar(
                select(ServiceResourceShare.id).where(
                    ServiceResourceShare.tenant_id == tenant_id, ServiceResourceShare.service_id == service_id,
                    ServiceResourceShare.resource_kind == kind, ServiceResourceShare.resource_id == existing.id)) is not None
            action = ("reuse" if existing and (existing.service_id in (None, service_id) or shared)
                      else "conflict" if existing else "create")
            actions.append({"kind": kind, "code": item["code"], "action": action,
                            "properties_pending": list(item.get("properties", []))})
    blocked = [a for a in actions if a["action"] == "conflict"]
    missing_deps = [d for d in deps if not d["installed"]]
    return {"socle": code, "version": manifest["version"], "manifest_hash": digest,
            "service_id": str(service_id), "dependencies": deps, "actions": actions,
            "conflicts": blocked, "missing_dependencies": missing_deps,
            "requires_follow_up": bool(manifest.get("workflows") or manifest.get("value_lists")
                                       or manifest.get("relations") or manifest.get("dashboards")
                                       or any(a.get("properties_pending") for a in actions))}


def install(db: Session, tenant_id, service_id, code: str, *, overrides: dict | None = None) -> dict[str, Any]:
    plan = preview(db, tenant_id, service_id, code)
    if plan["conflicts"]:
        raise Conflict("Socle installation has resource conflicts; resolve them before applying",
                       code="socle_conflict", details={"conflicts": plan["conflicts"]})
    if plan["missing_dependencies"]:
        raise Conflict("Required socle dependencies are not installed",
                       code="socle_dependency_missing", details={"dependencies": plan["missing_dependencies"]})
    manifest, digest = load_manifest(code)
    installation = db.scalar(select(SocleInstallation).where(
        SocleInstallation.tenant_id == tenant_id, SocleInstallation.service_id == service_id,
        SocleInstallation.socle_code == code))
    if installation and installation.manifest_hash == digest and installation.status in (
        InstallationStatus.completed, InstallationStatus.completed_with_warnings
    ):
        return {"installation_id": str(installation.id), "status": installation.status.value, "idempotent": True}
    if installation is None:
        installation = SocleInstallation(tenant_id=tenant_id, service_id=service_id, socle_code=code,
                                         catalog_version=manifest["version"], manifest_hash=digest,
                                         configuration={}, overrides=overrides or {})
        db.add(installation)
        db.flush()
    else:
        installation.status = InstallationStatus.applying
        installation.catalog_version = manifest["version"]
        installation.manifest_hash = digest
        installation.overrides = overrides or installation.overrides or {}
    installation.status = InstallationStatus.applying
    warnings = []
    if manifest.get("roles"):
        warnings.append("role permissions require an explicit tenant security mapping; no permissions are granted automatically")
    if overrides:
        warnings.append("overrides are retained for audit; automatic override application is not enabled yet")

    def record(key: str, kind: str, target_id, action: str, source: dict) -> None:
        item_hash = hashlib.sha256(json.dumps(source, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        row = db.scalar(select(SocleInstallationItem).where(
            SocleInstallationItem.tenant_id == tenant_id,
            SocleInstallationItem.installation_id == installation.id,
            SocleInstallationItem.resource_key == key))
        if row is None:
            row = SocleInstallationItem(tenant_id=tenant_id, installation_id=installation.id,
                                        resource_key=key, resource_kind=kind, target_id=target_id,
                                        action=action, source_hash=item_hash, status=action)
            db.add(row)
        else:
            row.target_id, row.action, row.source_hash, row.status = target_id, action, item_hash, action

    for item in manifest.get("roles", []):
        row = _existing(db, Role, tenant_id, item["code"])
        if row is None:
            row = Role(tenant_id=tenant_id, code=item["code"], name=item["label"], is_system=True)
            db.add(row)
            db.flush()
            action = "created"
        else:
            action = "reused"
        record(f"role:{item['code']}", "role", row.id, action, item)

    for name in manifest.get("groups", []):
        row = db.scalar(select(Group).where(Group.tenant_id == tenant_id, Group.name == name))
        if row is None:
            row = Group(tenant_id=tenant_id, name=name, description=f"Socle {code}")
            db.add(row)
            db.flush()
            action = "created"
        else:
            action = "reused"
        record(f"group:{name}", "group", row.id, action, {"name": name})

    for key, model, kind in (("document_types", DocumentType, "document_type"),
                             ("object_types", ObjectType, "object_type")):
        for item in manifest.get(key, []):
            row = _existing(db, model, tenant_id, item["code"])
            if row is None:
                fields = _configured_fields(item)
                if kind == "document_type":
                    row = DocumentType(
                        tenant_id=tenant_id, service_id=service_id, code=item["code"], name=item["label"],
                        description=f"Provisionné par le socle {code}.",
                        classification_hints=None if fields else
                            "Métadonnées à configurer : " + ", ".join(item.get("properties", [])),
                        is_active=fields is not None,
                    )
                else:
                    row = ObjectType(
                        tenant_id=tenant_id, service_id=service_id, code=item["code"], name=item["label"],
                        description=f"Provisionné par le socle {code}.", is_active=fields is not None,
                    )
                if fields is not None:
                    for field_data in fields:
                        row.fields.append(MetadataDefinition(tenant_id=tenant_id, **field_data))
                db.add(row)
                db.flush()
                action = "created" if fields is not None else "created_needs_schema"
            else:
                action = "reused"
            if item.get("properties") and _configured_fields(item) is None:
                warnings.append(f"{kind}:{item['code']}: metadata schema needs explicit data types and validation rules")
            record(f"{kind}:{item['code']}", kind, row.id, action, item)

    for workflow in manifest.get("workflows", []):
        warnings.append(f"workflow:{workflow['code']}: assignees and executable steps require tenant configuration")
        record(f"workflow:{workflow['code']}", "workflow", None, "needs_configuration", workflow)
    for section in ("value_lists", "relations", "dashboards"):
        if manifest.get(section):
            warnings.append(f"{section}: not provisioned by current schema engine")

    installation.status = InstallationStatus.completed_with_warnings if warnings else InstallationStatus.completed
    installation.last_error = None
    from datetime import UTC, datetime
    installation.completed_at = datetime.now(UTC)
    db.flush()
    return {"installation_id": str(installation.id), "status": installation.status.value,
            "idempotent": False, "warnings": warnings}
