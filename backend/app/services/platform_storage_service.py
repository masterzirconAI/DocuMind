"""Platform storage beyond Cloudflare R2: Amazon S3 (or S3-compatible), Azure Blob Storage and Azure Files.

One ``system_storage_config`` row per provider code. Exactly one platform storage receives new documents at a time
(R2 or one of these); enabling one disables the others. A provider can only be enabled after a successful write
test of exactly its current configuration. Documents record ``ps:<code>`` and stay readable on the storage they
were written to, even after another one is enabled. Secrets are encrypted and never returned (hint only)."""

from __future__ import annotations

import hashlib
import json
import threading
import time
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import NotFound, ValidationFailed
from app.models import Document, StorageHealthCheck, SystemStorageConfig
from app.security import secrets as secret_box
from app.services import storage_profile_service as profiles
from app.storage.base import StorageBackend, StorageError

PREFIX = "ps:"
CODES = ("s3", "azure_blob", "azure_files")
HELP: dict[str, dict[str, str]] = {
    "s3": {"console": "https://s3.console.aws.amazon.com/s3/buckets",
           "how": "Créez un bucket privé (région UE conseillée) et un utilisateur IAM limité à ce bucket "
                  "(s3:GetObject, s3:PutObject, s3:DeleteObject, s3:ListBucket). Pour un service compatible S3 "
                  "(OVHcloud, Scaleway, Wasabi, MinIO…), renseignez son point de terminaison."},
    "azure_blob": {"console": "https://portal.azure.com/#browse/Microsoft.Storage%2FStorageAccounts",
                   "how": "Compte de stockage → Conteneurs → créez un conteneur privé. Clé : Compte de stockage → "
                          "Clés d'accès (ou un jeton SAS avec lecture, écriture, suppression et liste)."},
    "azure_files": {"console": "https://portal.azure.com/#browse/Microsoft.Storage%2FStorageAccounts",
                    "how": "Compte de stockage → Partages de fichiers → créez un partage. Clé : Compte de stockage → "
                           "Clés d'accès (ou un jeton SAS)."},
}


class _Row:
    """Adapter so storage_profile_service.build() can build a backend from a platform row."""

    def __init__(self, row: SystemStorageConfig) -> None:
        self.provider, self.settings, self.secrets_encrypted = row.provider, row.settings or {}, row.secrets_encrypted


def provider_key(code: str) -> str:
    return PREFIX + code


def _secrets(row: SystemStorageConfig) -> dict[str, str]:
    return json.loads(secret_box.decrypt(row.secrets_encrypted)) if row.secrets_encrypted else {}


def _fingerprint(row: SystemStorageConfig) -> str:
    return hashlib.sha256(json.dumps([row.provider, row.settings or {}, row.secrets_encrypted or ""], sort_keys=True).encode()).hexdigest()


def build(row: SystemStorageConfig) -> StorageBackend:
    backend = profiles.build(_Row(row))  # type: ignore[arg-type]
    backend.name = provider_key(row.provider)
    return backend


# ------------------------------------------------------------------ runtime (storage factory)
_lock = threading.Lock()
_cache: dict[str, Any] = {"at": 0.0, "rows": None}
_backends: dict[str, StorageBackend] = {}
_TTL = 15.0


def invalidate() -> None:
    with _lock:
        _cache.update(at=0.0, rows=None)


def _rows() -> dict[str, SystemStorageConfig]:
    with _lock:
        if time.monotonic() - _cache["at"] < _TTL and _cache["rows"] is not None:
            return _cache["rows"]
    from app.database.session import session_scope

    with session_scope(bypass_rls=True) as db:
        rows = {r.provider: r for r in db.scalars(select(SystemStorageConfig).where(SystemStorageConfig.provider.in_(CODES)))}
        for r in rows.values():
            db.expunge(r)
    with _lock:
        _cache.update(at=time.monotonic(), rows=rows)
    return rows


def resolve(key: str) -> StorageBackend:
    """Backend for a "ps:<code>" document (readable even when that storage no longer receives new documents)."""
    row = _rows().get(key[len(PREFIX):])
    if row is None or not row.secrets_encrypted:
        raise StorageError(f"Platform storage '{key}' is not configured")
    fp = _fingerprint(row)
    backend = _backends.get(fp)
    if backend is None:
        backend = _backends[fp] = build(row)
    return backend


def enabled_code() -> str | None:
    return next((c for c, r in _rows().items() if r.enabled), None)


# ------------------------------------------------------------------ administration
def get(db: Session, code: str) -> SystemStorageConfig | None:
    if code not in CODES:
        raise NotFound("Unknown storage provider")
    return db.scalar(select(SystemStorageConfig).where(SystemStorageConfig.provider == code))


def view(db: Session, code: str, row: SystemStorageConfig | None) -> dict[str, Any]:
    spec = profiles.PROVIDERS[code]
    base = {"code": code, "label": spec["label"], "settings_fields": spec["settings"], "secret_fields": spec["secrets"],
            "required": spec["required"], **HELP[code]}
    if row is None:
        return {**base, "configured": False, "enabled": False, "settings": {}, "secrets_set": [], "secret_hint": None,
                "last_test": None, "ready_to_enable": False, "documents": 0}
    tested = row.config_fingerprint == _fingerprint(row)
    docs = int(db.scalar(select(func.count()).select_from(Document).where(Document.storage_provider == provider_key(code))) or 0)
    return {**base, "configured": bool(row.secrets_encrypted), "enabled": row.enabled, "settings": row.settings or {},
            "secrets_set": sorted(_secrets(row).keys()), "secret_hint": row.access_key_hint, "updated_at": row.updated_at,
            "last_test": None if row.last_test_at is None else {
                "status": row.last_test_status, "at": row.last_test_at, "latency_ms": row.last_test_latency_ms,
                "detail": row.last_test_detail, "write_ok": row.last_test_write_ok, "current": tested},
            "ready_to_enable": bool(tested and row.last_test_status == "CONNECTED" and row.last_test_write_ok),
            "documents": docs}


def save(db: Session, code: str, *, settings: dict[str, Any], secrets: dict[str, Any], actor_id: uuid.UUID) -> SystemStorageConfig:
    row = get(db, code)
    clean, sec = profiles._clean(code, settings, secrets, _secrets(row) if row else {})  # noqa: SLF001 - shared rules
    target = clean.get("bucket") or clean.get("container") or clean.get("share") or ""
    if row is None:
        row = SystemStorageConfig(provider=code, bucket=target[:63], region=clean.get("region") or "auto", protocol="https",
                                  storage_mode="private", enabled=False)
        db.add(row)
    before = _fingerprint(row) if row.id else None
    row.settings, row.bucket, row.region = clean, target[:63], clean.get("region") or "auto"
    row.endpoint_url = clean.get("endpoint_url") or None
    row.account_id = (clean.get("account_name") or "")[:64] or None
    row.secrets_encrypted = secret_box.encrypt(json.dumps(sec))
    v = sec.get("access_key_id") or sec.get("account_key") or sec.get("sas_token")
    row.access_key_hint = secret_box.hint(v) if v else None
    row.updated_by = actor_id
    db.flush()
    if before is not None and before != _fingerprint(row) and row.enabled:
        row.enabled = False  # material change: re-test before new documents go there again
    invalidate()
    return row


def test(db: Session, code: str, *, actor_id: uuid.UUID, write_test: bool = True) -> dict[str, Any]:
    row = get(db, code)
    if row is None or not row.secrets_encrypted:
        result: dict[str, Any] = {"status": "CONFIGURATION_ERROR", "detail": "Configuration incomplète", "latency_ms": None}
    else:
        try:
            result = build(row).test_connection(write_test=write_test)
        except Exception as exc:  # noqa: BLE001 - missing SDK, bad settings…
            result = {"status": "CONFIGURATION_ERROR", "detail": str(exc)[:300], "latency_ms": None}
        row.last_test_status, row.last_test_at = str(result.get("status")), datetime.now(UTC)
        row.last_test_latency_ms = result.get("latency_ms")  # type: ignore[assignment]
        row.last_test_detail = str(result.get("detail") or "")[:500]
        row.last_test_write_ok = bool(result.get("write_ok")) if write_test else None
        row.config_fingerprint = _fingerprint(row) if result.get("status") == "CONNECTED" else None
    db.add(StorageHealthCheck(kind="storage", provider=code, status=str(result.get("status")), latency_ms=result.get("latency_ms"),
                              detail=str(result.get("detail") or "")[:500],
                              data={"write_tested": write_test, "write_ok": result.get("write_ok")}, checked_by=actor_id))
    db.flush()
    invalidate()
    return result


def disable_all(db: Session, *, except_code: str | None = None) -> None:
    for r in db.scalars(select(SystemStorageConfig).where(SystemStorageConfig.provider.in_(CODES))):
        if r.provider != except_code:
            r.enabled = False
    db.flush()
    invalidate()


def set_enabled(db: Session, code: str, enabled: bool) -> SystemStorageConfig:
    from app.services import infrastructure_service as infra

    row = get(db, code)
    if row is None:
        raise ValidationFailed("Ce stockage n'est pas configuré", code="not_configured")
    if enabled:
        if not view(db, code, row)["ready_to_enable"]:
            raise ValidationFailed("Testez d'abord la connexion avec l'essai d'écriture : le dernier test réussi doit "
                                   "porter sur la configuration actuelle", code="test_required")
        disable_all(db, except_code=code)
        r2 = infra.get_config(db)
        if r2 is not None and r2.enabled:
            r2.enabled = False
            infra.invalidate()
    row.enabled = enabled
    db.flush()
    invalidate()
    return row


def overview(db: Session) -> dict[str, Any]:
    from app.core.config import get_settings
    from app.services import infrastructure_service as infra

    r2 = infra.get_config(db)
    items = [view(db, c, get(db, c)) for c in CODES]
    r2_docs = int(db.scalar(select(func.count()).select_from(Document).where(Document.storage_provider == "r2")) or 0)
    active = "r2" if r2 is not None and r2.enabled else next((i["code"] for i in items if i["enabled"]), None)
    return {"active": active, "default_provider": get_settings().storage_provider,
            "r2": {"code": "r2", "label": "Cloudflare R2", "configured": bool(r2 and r2.secret_access_key_encrypted),
                   "enabled": bool(r2 and r2.enabled), "documents": r2_docs},
            "providers": items}
