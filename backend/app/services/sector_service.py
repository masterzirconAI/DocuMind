"""Activate business sectors for an organisation (Pilot): one service per sector, loaded with its default socle
(the sector's own socle and its dependencies, e.g. "GED générique") plus optional additional socles.

Reference codes are unique per organisation, so a socle already installed in another service is not installed
twice: its document and object types are shared with the new service instead (explicit service shares)."""

from __future__ import annotations

import re
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import DomainError, ValidationFailed
from app.models import DocumentType, ObjectType, ServiceResourceShare, TenantService
from app.models.catalog import InstallationStatus, SocleInstallation
from app.services.socle_installer import CATALOG, install, load_manifest

BASE = "ged-generique"


def catalog() -> list[dict[str, Any]]:
    out = []
    for path in sorted(CATALOG.glob("*/v1.json")):
        m, _ = load_manifest(path.parent.name)
        out.append({"code": m["id"], "name": m["name"], "description": m.get("description"), "version": m["version"],
                    "dependencies": [d.split("@", 1)[0] for d in m.get("dependencies", [])],
                    "document_types": [{"code": d["code"], "label": d.get("label") or d.get("name") or d["code"]}
                                       for d in m.get("document_types", [])],
                    "object_types": len(m.get("object_types", [])), "workflows": len(m.get("workflows", [])),
                    "is_base": m["id"] == BASE})
    return out


def resolve(codes: list[str]) -> list[str]:
    """The requested socles plus their dependencies, dependencies first, each once."""
    known = {c["code"]: c for c in catalog()}
    ordered: list[str] = []

    def visit(code: str, trail: tuple[str, ...] = ()) -> None:
        if code not in known:
            raise ValidationFailed(f"Unknown socle: {code}", code="unknown_socle")
        if code in trail:
            raise ValidationFailed("Socle dependency cycle", code="socle_cycle")
        for dep in known[code]["dependencies"]:
            visit(dep, (*trail, code))
        if code not in ordered:
            ordered.append(code)

    for c in codes:
        visit(c)
    return ordered


def _installed_elsewhere(db: Session, tenant_id: uuid.UUID, service_id: uuid.UUID, code: str) -> SocleInstallation | None:
    return db.scalar(select(SocleInstallation).where(
        SocleInstallation.tenant_id == tenant_id, SocleInstallation.socle_code == code,
        SocleInstallation.service_id != service_id,
        SocleInstallation.status.in_([InstallationStatus.completed, InstallationStatus.completed_with_warnings])).limit(1))


def _share_socle(db: Session, tenant_id: uuid.UUID, target: TenantService, code: str, actor_id: uuid.UUID) -> int:
    manifest, _ = load_manifest(code)
    shared = 0
    for kind, model, key in (("document_type", DocumentType, "document_types"), ("object_type", ObjectType, "object_types")):
        for item in manifest.get(key, []):
            res = db.scalar(select(model).where(model.tenant_id == tenant_id, model.code == item["code"]))
            if res is None or res.service_id in (None, target.id):
                continue
            exists = db.scalar(select(ServiceResourceShare.id).where(
                ServiceResourceShare.tenant_id == tenant_id, ServiceResourceShare.service_id == target.id,
                ServiceResourceShare.resource_kind == kind, ServiceResourceShare.resource_id == res.id))
            if exists is None:
                db.add(ServiceResourceShare(tenant_id=tenant_id, service_id=target.id, resource_kind=kind,
                                            resource_id=res.id, created_by=actor_id))
                shared += 1
    db.flush()
    return shared


def _share_conflicts(db: Session, tenant_id: uuid.UUID, target: TenantService, details: Any, actor_id: uuid.UUID) -> bool:
    conflicts = (details or {}).get("conflicts") or []
    models = {"document_type": DocumentType, "object_type": ObjectType}
    if not conflicts or any(c.get("kind") not in models for c in conflicts):
        return False  # role conflicts and the like need a human decision
    for c in conflicts:
        model = models[c["kind"]]
        res = db.scalar(select(model).where(model.tenant_id == tenant_id, model.code == c["code"]))
        if res is None or res.service_id is None:
            return False
        if db.scalar(select(ServiceResourceShare.id).where(
                ServiceResourceShare.tenant_id == tenant_id, ServiceResourceShare.service_id == target.id,
                ServiceResourceShare.resource_kind == c["kind"], ServiceResourceShare.resource_id == res.id)) is None:
            db.add(ServiceResourceShare(tenant_id=tenant_id, service_id=target.id, resource_kind=c["kind"],
                                        resource_id=res.id, created_by=actor_id))
    db.flush()
    return True


def ensure_service(db: Session, tenant_id: uuid.UUID, code: str, name: str) -> tuple[TenantService, bool]:
    code = re.sub(r"[^A-Z0-9_]", "_", code.strip().upper())[:60].strip("_")
    if not re.fullmatch(r"[A-Z][A-Z0-9_]{1,59}", code):
        raise ValidationFailed("Invalid service code", code="invalid_service_code")
    service = db.scalar(select(TenantService).where(TenantService.tenant_id == tenant_id, TenantService.code == code))
    if service is not None:
        if not service.is_active:
            service.is_active = True
        return service, False
    service = TenantService(tenant_id=tenant_id, code=code, name=name.strip() or code)
    db.add(service)
    db.flush()
    return service, True


def activate(db: Session, tenant_id: uuid.UUID, *, service_code: str, service_name: str, socles: list[str],
             actor_id: uuid.UUID) -> dict[str, Any]:
    service, created = ensure_service(db, tenant_id, service_code, service_name)
    steps: list[dict[str, Any]] = []
    for code in resolve(socles):
        other = _installed_elsewhere(db, tenant_id, service.id, code)
        mine = db.scalar(select(SocleInstallation).where(
            SocleInstallation.tenant_id == tenant_id, SocleInstallation.service_id == service.id,
            SocleInstallation.socle_code == code))
        try:
            with db.begin_nested():
                if mine is None and other is not None:
                    n = _share_socle(db, tenant_id, service, code, actor_id)
                    owner = db.get(TenantService, other.service_id)
                    steps.append({"socle": code, "status": "shared", "shared_resources": n,
                                  "from_service": owner.name if owner else None})
                else:
                    try:
                        r = install(db, tenant_id, service.id, code)
                    except DomainError as exc:
                        # Same reference codes already owned by another service (e.g. "customer"): share them, retry.
                        if exc.code != "socle_conflict" or not _share_conflicts(db, tenant_id, service, exc.details, actor_id):
                            raise
                        r = install(db, tenant_id, service.id, code)
                    steps.append({"socle": code, "status": "already_installed" if r.get("idempotent") else r["status"],
                                  "installation_id": r.get("installation_id")})
        except DomainError as exc:
            steps.append({"socle": code, "status": "error", "error": exc.message, "code": exc.code,
                          "details": getattr(exc, "details", None)})
    return {"service": {"id": str(service.id), "code": service.code, "name": service.name, "created": created},
            "steps": steps, "ok": all(s["status"] != "error" for s in steps)}


def overview(db: Session, tenant_id: uuid.UUID) -> list[dict[str, Any]]:
    services = db.scalars(select(TenantService).where(TenantService.tenant_id == tenant_id).order_by(TenantService.name))
    rows = db.scalars(select(SocleInstallation).where(SocleInstallation.tenant_id == tenant_id))
    by_service: dict[uuid.UUID, list[dict[str, Any]]] = {}
    for r in rows:
        by_service.setdefault(r.service_id, []).append(
            {"code": r.socle_code, "version": r.catalog_version,
             "status": r.status.value if hasattr(r.status, "value") else r.status})
    shares = db.execute(select(ServiceResourceShare.service_id, ServiceResourceShare.resource_kind)
                        .where(ServiceResourceShare.tenant_id == tenant_id)).all()
    shared: dict[uuid.UUID, int] = {}
    for sid, _ in shares:
        shared[sid] = shared.get(sid, 0) + 1
    return [{"id": str(s.id), "code": s.code, "name": s.name, "is_active": s.is_active,
             "socles": by_service.get(s.id, []), "shared_resources": shared.get(s.id, 0)} for s in services]
