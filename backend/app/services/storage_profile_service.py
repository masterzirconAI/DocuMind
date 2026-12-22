"""Organisation storage choice ("arbitrage" by the tenant administrator).

Profiles: Cloudflare R2, Amazon S3 (or S3-compatible), Azure Blob Storage, Azure Files. A profile is activated only
after a successful write test of exactly its current configuration. New documents go to the active profile, else to
the platform storage. A document always stays readable on the storage it was written to.
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import Conflict, NotFound, ValidationFailed
from app.models import Document, TenantStorageProfile
from app.security import secrets as secret_box
from app.storage.base import StorageBackend, StorageError

PREFIX = "tp:"
PROVIDERS: dict[str, dict[str, Any]] = {
    "r2": {"label": "Cloudflare R2", "settings": ["account_id", "bucket", "endpoint_url"], "secrets": ["access_key_id", "secret_access_key"],
           "required": ["bucket", "access_key_id", "secret_access_key"]},
    "s3": {"label": "Amazon S3", "settings": ["region", "bucket", "endpoint_url"], "secrets": ["access_key_id", "secret_access_key"],
           "required": ["region", "bucket", "access_key_id", "secret_access_key"]},
    "azure_blob": {"label": "Azure Blob Storage", "settings": ["account_name", "container", "endpoint_suffix"],
                   "secrets": ["account_key", "sas_token"], "required": ["account_name", "container"]},
    "azure_files": {"label": "Azure Files (partage de fichiers)", "settings": ["account_name", "share", "endpoint_suffix"],
                    "secrets": ["account_key", "sas_token"], "required": ["account_name", "share"]},
}
_BUCKET = re.compile(r"^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$")
_ACCOUNT = re.compile(r"^[a-z0-9]{3,24}$")
_cache: dict[str, StorageBackend] = {}


def provider_key(profile_id: uuid.UUID) -> str:
    """Stored in documents.storage_provider (30 chars max): "tp:" + base32 of the id."""
    return PREFIX + base64.b32encode(profile_id.bytes).decode().rstrip("=").lower()


def profile_id_of(key: str) -> uuid.UUID:
    raw = key[len(PREFIX):].upper()
    return uuid.UUID(bytes=base64.b32decode(raw + "=" * (-len(raw) % 8)))


def _secrets(row: TenantStorageProfile) -> dict[str, str]:
    return json.loads(secret_box.decrypt(row.secrets_encrypted)) if row.secrets_encrypted else {}


def _fingerprint(row: TenantStorageProfile) -> str:
    return hashlib.sha256(json.dumps([row.provider, row.settings, row.secrets_encrypted or ""], sort_keys=True).encode()).hexdigest()


def build(row: TenantStorageProfile) -> StorageBackend:
    s, sec = row.settings or {}, _secrets(row)
    if row.provider == "r2":
        from app.storage.r2 import CloudflareR2StorageProvider, endpoint_for

        endpoint = s.get("endpoint_url") or (endpoint_for(s["account_id"]) if s.get("account_id") else None)
        if not endpoint:
            raise StorageError("R2 requires an account id or an endpoint")
        return CloudflareR2StorageProvider(endpoint_url=endpoint, bucket=s["bucket"], region="auto",
                                           access_key_id=sec.get("access_key_id", ""), secret_access_key=sec.get("secret_access_key", ""))
    if row.provider == "s3":
        from app.storage.r2 import AwsS3StorageProvider

        return AwsS3StorageProvider(endpoint_url=s.get("endpoint_url") or None, bucket=s["bucket"], region=s.get("region") or "eu-west-3",
                                    access_key_id=sec.get("access_key_id", ""), secret_access_key=sec.get("secret_access_key", ""))
    if row.provider == "azure_blob":
        from app.storage.azure import AzureBlobStorageProvider

        return AzureBlobStorageProvider(account_name=s["account_name"], container=s["container"], account_key=sec.get("account_key"),
                                        sas_token=sec.get("sas_token"), endpoint_suffix=s.get("endpoint_suffix") or "core.windows.net")
    if row.provider == "azure_files":
        from app.storage.azure import AzureFilesStorageProvider

        return AzureFilesStorageProvider(account_name=s["account_name"], share=s["share"], account_key=sec.get("account_key"),
                                         sas_token=sec.get("sas_token"), endpoint_suffix=s.get("endpoint_suffix") or "core.windows.net")
    raise StorageError(f"Unknown storage provider '{row.provider}'")


def _load(profile_id: uuid.UUID) -> TenantStorageProfile | None:
    from app.database.session import session_scope

    with session_scope(bypass_rls=True) as db:
        row = db.get(TenantStorageProfile, profile_id)
        if row is not None:
            db.expunge(row)
        return row


def resolve(key: str) -> StorageBackend:
    """Storage backend for a "tp:…" provider key (documents already written there stay readable when inactive)."""
    row = _load(profile_id_of(key))
    if row is None:
        raise StorageError("Storage profile not found")
    fp = _fingerprint(row)
    backend = _cache.get(fp)
    if backend is None:
        backend = _cache[fp] = build(row)
        backend.name = provider_key(row.id)  # documents record where they live
    return backend


def active_for(tenant_id: uuid.UUID) -> StorageBackend | None:
    from app.database.session import session_scope

    with session_scope(bypass_rls=True) as db:
        pid = db.scalar(select(TenantStorageProfile.id).where(TenantStorageProfile.tenant_id == tenant_id,
                                                              TenantStorageProfile.is_active))
    return resolve(provider_key(pid)) if pid else None


# ------------------------------------------------------------------ administration
def _clean(provider: str, settings: dict[str, Any], secrets: dict[str, Any], existing: dict[str, str]) -> tuple[dict, dict]:
    spec = PROVIDERS.get(provider)
    if spec is None:
        raise ValidationFailed("Unknown storage provider", code="invalid_provider")
    out = {k: str(settings.get(k) or "").strip() for k in spec["settings"] if str(settings.get(k) or "").strip()}
    sec = dict(existing)
    for k in spec["secrets"]:
        v = str(secrets.get(k) or "").strip()
        if v:
            sec[k] = v
    for k in spec["required"]:
        if not (out.get(k) or sec.get(k)):
            raise ValidationFailed(f"Missing field: {k}", code="missing_field", details={"field": k})
    if provider in ("r2", "s3") and not _BUCKET.match(out["bucket"]):
        raise ValidationFailed("Invalid bucket name", code="invalid_bucket")
    if provider == "r2" and not (out.get("account_id") or out.get("endpoint_url")):
        raise ValidationFailed("Enter the Cloudflare account id", code="missing_field", details={"field": "account_id"})
    if out.get("endpoint_url") and not out["endpoint_url"].startswith("https://"):
        raise ValidationFailed("The endpoint must start with https://", code="invalid_endpoint")
    if provider.startswith("azure"):
        if not _ACCOUNT.match(out["account_name"]):
            raise ValidationFailed("Azure account names are 3-24 lowercase letters or digits", code="invalid_account")
        if not (sec.get("account_key") or sec.get("sas_token")):
            raise ValidationFailed("Enter an account key or a SAS token", code="missing_field", details={"field": "account_key"})
    return out, sec


def _hint(sec: dict[str, str]) -> str | None:
    v = sec.get("access_key_id") or sec.get("account_key") or sec.get("sas_token")
    return secret_box.hint(v) if v else None


def view(db: Session, row: TenantStorageProfile) -> dict[str, Any]:
    docs = int(db.scalar(select(func.count()).select_from(Document).where(Document.storage_provider == provider_key(row.id))) or 0)
    return {"id": row.id, "name": row.name, "provider": row.provider, "provider_label": PROVIDERS[row.provider]["label"],
            "settings": row.settings, "secret_hint": row.secret_hint,
            "secret_fields": sorted(_secrets(row).keys()), "is_active": row.is_active,
            "last_test_status": row.last_test_status, "last_test_at": row.last_test_at, "last_test_detail": row.last_test_detail,
            "last_test_latency_ms": row.last_test_latency_ms, "tested": row.tested_fingerprint == _fingerprint(row),
            "documents": docs, "created_at": row.created_at}


def overview(db: Session, tenant_id: uuid.UUID) -> dict[str, Any]:
    from app.services import infrastructure_service
    from app.storage.providers import platform_storage_label

    rows = db.scalars(select(TenantStorageProfile).where(TenantStorageProfile.tenant_id == tenant_id)
                      .order_by(TenantStorageProfile.created_at)).all()
    keys = [provider_key(r.id) for r in rows]
    platform_docs = int(db.scalar(select(func.count()).select_from(Document).where(
        Document.tenant_id == tenant_id, Document.storage_provider.not_in(keys) if keys else True)) or 0)
    return {"platform": {"label": platform_storage_label(), "r2": infrastructure_service.r2_enabled(), "documents": platform_docs},
            "active_profile_id": next((r.id for r in rows if r.is_active), None),
            "profiles": [view(db, r) for r in rows],
            "providers": [{"code": k, "label": v["label"], "settings": v["settings"], "secrets": v["secrets"]} for k, v in PROVIDERS.items()]}


def _get(db: Session, tenant_id: uuid.UUID, profile_id: uuid.UUID) -> TenantStorageProfile:
    row = db.get(TenantStorageProfile, profile_id)
    if row is None or row.tenant_id != tenant_id:
        raise NotFound("Storage profile not found")
    return row


def create(db: Session, tenant_id: uuid.UUID, *, name: str, provider: str, settings: dict, secrets: dict,
           actor_id: uuid.UUID) -> TenantStorageProfile:
    s, sec = _clean(provider, settings, secrets, {})
    row = TenantStorageProfile(tenant_id=tenant_id, name=name.strip()[:120] or PROVIDERS[provider]["label"], provider=provider,
                               settings=s, secrets_encrypted=secret_box.encrypt(json.dumps(sec)), secret_hint=_hint(sec),
                               created_by=actor_id)
    db.add(row)
    db.flush()
    return row


def update(db: Session, tenant_id: uuid.UUID, profile_id: uuid.UUID, *, name: str | None, settings: dict,
           secrets: dict) -> TenantStorageProfile:
    row = _get(db, tenant_id, profile_id)
    s, sec = _clean(row.provider, settings, secrets, _secrets(row))
    if row.is_active and (s != row.settings or sec != _secrets(row)):
        raise Conflict("Switch new documents to another storage before changing the active one", code="profile_active")
    if name:
        row.name = name.strip()[:120]
    row.settings, row.secrets_encrypted, row.secret_hint = s, secret_box.encrypt(json.dumps(sec)), _hint(sec)
    db.flush()
    return row


def test(db: Session, tenant_id: uuid.UUID, profile_id: uuid.UUID) -> dict[str, Any]:
    row = _get(db, tenant_id, profile_id)
    try:
        result = build(row).test_connection(write_test=True)
    except StorageError as exc:
        result = {"status": "CONFIGURATION_ERROR", "detail": str(exc), "latency_ms": None}
    row.last_test_status, row.last_test_at = str(result.get("status")), datetime.now(UTC)
    row.last_test_detail, row.last_test_latency_ms = str(result.get("detail") or "")[:500], result.get("latency_ms")  # type: ignore[assignment]
    row.tested_fingerprint = _fingerprint(row) if result.get("status") == "CONNECTED" and result.get("write_ok") else None
    db.flush()
    return {**result, "profile": view(db, row)}


def choose(db: Session, tenant_id: uuid.UUID, profile_id: uuid.UUID | None) -> dict[str, Any]:
    """profile_id=None → the platform storage. Otherwise the profile must have passed a write test as configured."""
    rows = db.scalars(select(TenantStorageProfile).where(TenantStorageProfile.tenant_id == tenant_id)).all()
    target = None
    if profile_id is not None:
        target = next((r for r in rows if r.id == profile_id), None)
        if target is None:
            raise NotFound("Storage profile not found")
        if target.tested_fingerprint != _fingerprint(target):
            raise ValidationFailed("Run a successful connection test before choosing this storage", code="profile_not_tested")
    for r in rows:
        r.is_active = False
    db.flush()  # the partial unique index allows only one active profile
    if target is not None:
        target.is_active = True
        db.flush()
    return overview(db, tenant_id)


def delete(db: Session, tenant_id: uuid.UUID, profile_id: uuid.UUID) -> str:
    row = _get(db, tenant_id, profile_id)
    if row.is_active:
        raise Conflict("This storage receives new documents: choose another one first", code="profile_active")
    held = int(db.scalar(select(func.count()).select_from(Document).where(Document.storage_provider == provider_key(row.id))) or 0)
    if held:
        raise Conflict("Documents are stored here: the profile can be deactivated but not deleted", code="profile_in_use",
                       details={"documents": held})
    name = row.name
    db.delete(row)
    db.flush()
    return name
