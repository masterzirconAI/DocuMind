"""Infrastructure & storage administration (platform level): database health, Cloudflare R2 configuration.

Secrets are encrypted with the deployment key (DOCUMIND_ENCRYPTION_KEY) and never leave the server: reads return
a masked hint only. Changing the endpoint, bucket or credentials requires a new successful test before R2 can be
(re-)enabled for new documents."""

from __future__ import annotations

import hashlib
import logging
import threading
import time
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import ValidationFailed
from app.models import StorageHealthCheck, SystemStorageConfig
from app.security import secrets

log = logging.getLogger(__name__)

R2 = "r2"
DEFAULTS: dict[str, Any] = {
    "provider": R2, "provider_label": "Cloudflare R2", "connection_type": "S3 Compatible API", "protocol": "https",
    "account_id": "", "endpoint_url": "https://{ACCOUNT_ID}.r2.cloudflarestorage.com", "region": "auto",
    "bucket": "documind-ai-storage", "authentication": "Access Key ID / Secret Access Key", "storage_mode": "private",
    "public_access": False, "enabled": False, "versioning": "Application-managed document versioning",
}

# ------------------------------------------------------------------ runtime cache (used by get_storage)
_lock = threading.Lock()
_runtime: dict[str, Any] = {"at": 0.0, "value": None}
_TTL = 15.0


def invalidate() -> None:
    with _lock:
        _runtime.update(at=0.0, value=None)


def _fingerprint(row: SystemStorageConfig) -> str:
    raw = "|".join([row.endpoint_url or "", row.bucket or "", row.region or "", row.access_key_id_encrypted or "",
                    row.secret_access_key_encrypted or ""])
    return hashlib.sha256(raw.encode()).hexdigest()


def load_r2_runtime() -> dict[str, Any] | None:
    """Decrypted R2 settings for the storage factory (cached a few seconds, invalidated on every change)."""
    with _lock:
        if time.monotonic() - _runtime["at"] < _TTL:
            return _runtime["value"]
    from app.database.session import session_scope

    value: dict[str, Any] | None = None
    with session_scope(bypass_rls=True) as db:
        row = db.scalar(select(SystemStorageConfig).where(SystemStorageConfig.provider == R2))
        if row is not None and row.access_key_id_encrypted and row.secret_access_key_encrypted and row.endpoint_url:
            value = {"endpoint_url": row.endpoint_url, "bucket": row.bucket, "region": row.region,
                     "access_key_id": secrets.decrypt(row.access_key_id_encrypted),
                     "secret_access_key": secrets.decrypt(row.secret_access_key_encrypted),
                     "enabled": row.enabled, "fingerprint": _fingerprint(row)}
    with _lock:
        _runtime.update(at=time.monotonic(), value=value)
    return value


def r2_enabled() -> bool:
    cfg = load_r2_runtime()
    return bool(cfg and cfg["enabled"])


# ------------------------------------------------------------------ configuration
def get_config(db: Session) -> SystemStorageConfig | None:
    return db.scalar(select(SystemStorageConfig).where(SystemStorageConfig.provider == R2))


def config_out(row: SystemStorageConfig | None) -> dict[str, Any]:
    if row is None:
        return {**DEFAULTS, "configured": False, "access_key_id_hint": None, "secret_access_key_set": False,
                "last_test": None, "ready_to_enable": False}
    tested_current = row.config_fingerprint == _fingerprint(row)
    return {
        **DEFAULTS, "configured": True, "account_id": row.account_id or "", "endpoint_url": row.endpoint_url or "",
        "bucket": row.bucket, "region": row.region, "protocol": row.protocol, "storage_mode": row.storage_mode,
        "enabled": row.enabled, "access_key_id_hint": row.access_key_hint,
        "secret_access_key_set": bool(row.secret_access_key_encrypted), "updated_at": row.updated_at,
        "last_test": None if row.last_test_at is None else {
            "status": row.last_test_status, "at": row.last_test_at, "latency_ms": row.last_test_latency_ms,
            "detail": row.last_test_detail, "write_ok": row.last_test_write_ok, "current": tested_current},
        "ready_to_enable": bool(tested_current and row.last_test_status == "CONNECTED" and row.last_test_write_ok),
    }


def save_config(db: Session, *, actor_id: uuid.UUID, account_id: str | None, endpoint_url: str | None, bucket: str,
                region: str, access_key_id: str | None, secret_access_key: str | None) -> SystemStorageConfig:
    from app.storage.r2 import endpoint_for

    account_id = (account_id or "").strip()
    endpoint = (endpoint_url or "").strip() or (endpoint_for(account_id) if account_id else "")
    if "{ACCOUNT_ID}" in endpoint:
        endpoint = endpoint_for(account_id) if account_id else ""
    if not endpoint:
        raise ValidationFailed("Renseignez l'Account ID ou l'adresse du point de terminaison", code="endpoint_required")
    if not endpoint.startswith("https://"):
        raise ValidationFailed("Le point de terminaison doit être en HTTPS", code="https_required")
    row = get_config(db)
    if row is None:
        row = SystemStorageConfig(provider=R2, bucket=bucket, region=region or "auto", protocol="https",
                                  storage_mode="private", enabled=False)
        db.add(row)
    before = _fingerprint(row) if row.id else None
    row.account_id, row.endpoint_url, row.bucket, row.region = account_id or None, endpoint, bucket, region or "auto"
    if access_key_id:
        row.access_key_id_encrypted = secrets.encrypt(access_key_id.strip())
        row.access_key_hint = secrets.hint(access_key_id.strip())
    if secret_access_key:
        row.secret_access_key_encrypted = secrets.encrypt(secret_access_key.strip())
    row.updated_by = actor_id
    db.flush()
    if before is not None and before != _fingerprint(row) and row.enabled:
        row.enabled = False  # material change: new documents go back to the default storage until re-tested
        log.info("r2_disabled_after_config_change")
    invalidate()
    return row


def test_connection(db: Session, *, actor_id: uuid.UUID, write_test: bool) -> dict[str, Any]:
    row = get_config(db)
    if row is None or not (row.access_key_id_encrypted and row.secret_access_key_encrypted and row.endpoint_url):
        result: dict[str, Any] = {"status": "CONFIGURATION_ERROR", "detail": "Configuration incomplète (identifiants manquants)",
                                  "latency_ms": None, "write_tested": write_test}
    else:
        from app.storage.r2 import CloudflareR2StorageProvider

        try:
            provider = CloudflareR2StorageProvider(
                endpoint_url=row.endpoint_url, bucket=row.bucket, region=row.region,
                access_key_id=secrets.decrypt(row.access_key_id_encrypted),
                secret_access_key=secrets.decrypt(row.secret_access_key_encrypted))
            result = provider.test_connection(write_test=write_test)
        except Exception as exc:  # noqa: BLE001 - invalid endpoint, undecryptable secret…
            from app.storage.r2 import classify

            status, detail = classify(exc)
            result = {"status": status, "detail": detail, "latency_ms": None, "write_tested": write_test}
        row.last_test_status, row.last_test_at = str(result["status"]), datetime.now(UTC)
        row.last_test_latency_ms = result.get("latency_ms")  # type: ignore[assignment]
        row.last_test_detail = str(result.get("detail") or "")[:500]
        row.last_test_write_ok = bool(result.get("write_ok")) if write_test else None
        row.config_fingerprint = _fingerprint(row) if result["status"] == "CONNECTED" else None
    db.add(StorageHealthCheck(kind="storage", provider=R2, status=str(result["status"]),
                              latency_ms=result.get("latency_ms"), detail=str(result.get("detail") or "")[:500],
                              data={"write_tested": write_test, "write_ok": result.get("write_ok")}, checked_by=actor_id))
    db.flush()
    return result


def r2_provider(db: Session) -> Any:
    """The platform's R2 provider built from the saved configuration (None when incomplete)."""
    row = get_config(db)
    if row is None or not (row.access_key_id_encrypted and row.secret_access_key_encrypted and row.endpoint_url):
        return None
    from app.storage.r2 import CloudflareR2StorageProvider

    return CloudflareR2StorageProvider(endpoint_url=row.endpoint_url, bucket=row.bucket, region=row.region,
                                       access_key_id=secrets.decrypt(row.access_key_id_encrypted),
                                       secret_access_key=secrets.decrypt(row.secret_access_key_encrypted))


def browsable(db: Session, code: str | None) -> tuple[str, Any, str, str | None]:
    """(code, provider, container name, account) of the platform storage to browse: the one asked for, else the one
    receiving new documents, else the first configured one."""
    from app.services import platform_storage_service as ps

    order = [code] if code else []
    r2row = get_config(db)
    if not code:
        if r2row is not None and r2row.enabled:
            order.append(R2)
        order += [c for c in ps.CODES if (r := ps.get(db, c)) is not None and r.enabled]
        order += [R2, *ps.CODES]
    for c in order:
        if c == R2:
            p = r2_provider(db)
            if p is not None:
                return R2, p, r2row.bucket, r2row.account_id  # type: ignore[union-attr]
        else:
            row = ps.get(db, c)
            if row is not None and row.secrets_encrypted:
                return c, ps.build(row), row.bucket, row.account_id
        if code:
            break
    raise ValidationFailed("Stockage non configuré")


def browse(db: Session, prefix: str, token: str | None, code: str | None = None) -> dict[str, Any]:
    """Pilot's view of the bucket: one level, with organisation and document names next to the stored keys."""
    from app.models import Document, Tenant

    code, provider, bucket, account = browsable(db, code)
    try:
        page = provider.browse(prefix, token)
    except Exception as exc:  # noqa: BLE001
        raise ValidationFailed(f"Lecture du bucket impossible : {str(exc)[:200]}") from exc
    names: dict[str, str] = {}
    for f in page["folders"]:
        part = f[len(prefix):].strip("/")
        try:
            uid = uuid.UUID(part)
        except ValueError:
            continue
        t = db.get(Tenant, uid)
        d = None if t else db.get(Document, uid)
        if t is not None:
            names[f] = f"Organisation · {t.name}"
        elif d is not None:
            names[f] = f"Document · {d.title}"
    docs: dict[str, Any] = {}
    for o in page["objects"]:
        for seg in o["key"].split("/"):
            try:
                uid = uuid.UUID(seg[:36])
            except ValueError:
                continue
            d = db.get(Document, uid)
            if d is not None:
                docs[o["key"]] = {"id": str(d.id), "title": d.title, "tenant_id": str(d.tenant_id)}
                break
    return {"provider": code, "bucket": bucket, "account_id": account, "prefix": prefix,
            "folders": [{"prefix": f, "name": f[len(prefix):].rstrip("/"), "label": names.get(f)} for f in page["folders"]],
            "objects": [{**o, "name": o["key"][len(prefix):], "document": docs.get(o["key"])} for o in page["objects"]],
            "next_token": page["next_token"]}


def object_link(db: Session, key: str, code: str | None = None) -> dict[str, Any]:
    _, provider, _, _ = browsable(db, code)
    info = provider.object_details(key)
    if info is None:
        raise ValidationFailed("Objet introuvable dans le bucket")
    url = provider.generate_presigned_download_url(key, file_name=key.rsplit("/", 1)[-1], expires_in=120)
    return {**info, "url": url, "expires_in": 120}


def set_enabled(db: Session, enabled: bool) -> SystemStorageConfig:
    row = get_config(db)
    if row is None:
        raise ValidationFailed("Cloudflare R2 n'est pas configuré", code="not_configured")
    if enabled and not config_out(row)["ready_to_enable"]:
        raise ValidationFailed("Testez d'abord la connexion avec l'essai d'écriture : le dernier test réussi doit "
                               "porter sur la configuration actuelle", code="test_required")
    if enabled:  # only one platform storage receives new documents
        from app.services import platform_storage_service

        platform_storage_service.disable_all(db)
    row.enabled = enabled
    db.flush()
    invalidate()
    return row


# ------------------------------------------------------------------ database health
def _db_provider(url: str) -> str:
    host = url.split("@")[-1].split("/")[0].lower()
    if "supabase" in host:
        return "Supabase (PostgreSQL)"
    if host.startswith(("localhost", "127.0.0.1", "db:", "postgres")):
        return "PostgreSQL (local)"
    return "PostgreSQL"


def database_health(db: Session | None = None, *, actor_id: uuid.UUID | None = None,
                    url: str | None = None, timeout: int = 5) -> dict[str, Any]:
    """Real, read-only connectivity check with a dedicated short-lived connection (SELECT 1)."""
    import psycopg

    settings = get_settings()
    raw = (url or settings.database_url).replace("postgresql+psycopg://", "postgresql://")
    out: dict[str, Any] = {"provider": _db_provider(raw), "checked_at": datetime.now(UTC).isoformat()}
    started = time.perf_counter()
    try:
        with psycopg.connect(raw, connect_timeout=timeout, options=f"-c statement_timeout={timeout * 1000}") as conn:
            row = conn.execute("SELECT 1, current_database(), current_setting('server_version')").fetchone()
        out.update(status="CONNECTED", database=row[1], version=f"PostgreSQL {row[2]}", detail=None)  # type: ignore[index]
    except psycopg.OperationalError as exc:
        msg = str(exc).lower()
        if "password authentication failed" in msg or "authentication" in msg:
            code, detail = "AUTHENTICATION_FAILED", "Authentification refusée par la base"
        elif "timeout" in msg or "timed out" in msg:
            code, detail = "TIMEOUT", f"Pas de réponse en {timeout} s"
        elif "does not exist" in msg:
            code, detail = "DATABASE_NOT_FOUND", "La base demandée n'existe pas"
        else:
            code, detail = "UNAVAILABLE", "Base injoignable (service arrêté, réseau ou adresse)"
        out.update(status="DISCONNECTED", error_code=code, detail=detail, database=None, version=None)
    except Exception as exc:  # noqa: BLE001
        out.update(status="DISCONNECTED", error_code="ERROR", detail=type(exc).__name__, database=None, version=None)
    out["latency_ms"] = round((time.perf_counter() - started) * 1000)
    if db is not None:
        db.add(StorageHealthCheck(kind="database", provider=out["provider"], status=out["status"],
                                  latency_ms=out["latency_ms"], detail=out.get("detail"),
                                  data={"error_code": out.get("error_code")}, checked_by=actor_id))
        db.flush()
    return out


def last_checks(db: Session, kind: str, limit: int = 10) -> list[dict[str, Any]]:
    rows = db.scalars(select(StorageHealthCheck).where(StorageHealthCheck.kind == kind)
                      .order_by(StorageHealthCheck.created_at.desc()).limit(limit))
    return [{"status": r.status, "latency_ms": r.latency_ms, "detail": r.detail, "at": r.created_at, "data": r.data}
            for r in rows]


# ------------------------------------------------------------------ reconciliation
def reconcile(db: Session, *, actor_id: uuid.UUID | None = None, sample: int = 50) -> dict[str, Any]:
    """Compare the R2 bucket with the database (read-only on both sides): objects with no version referencing them
    (orphans, e.g. an upload whose transaction rolled back) and versions whose object is missing. Nothing is deleted:
    the report is for a human decision."""
    from app.models import Document, DocumentVersion
    from app.storage.providers import get_storage
    from app.storage.r2 import TEST_PREFIX

    started = time.perf_counter()
    storage = get_storage(R2)
    objects = {str(o["key"]) for o in storage.list_document_versions("tenants/")}
    rows = db.execute(select(DocumentVersion.storage_path, DocumentVersion.tenant_id, DocumentVersion.document_id)
                      .join(Document, Document.id == DocumentVersion.document_id)
                      .where(Document.storage_provider == R2)).all()
    referenced = {r.storage_path for r in rows}
    orphans = sorted(k for k in objects - referenced if not k.startswith(TEST_PREFIX))
    missing = sorted(referenced - objects)
    result = {"objects": len(objects), "versions": len(referenced), "orphans": len(orphans), "missing": len(missing),
              "orphan_samples": orphans[:sample], "missing_samples": missing[:sample],
              "latency_ms": round((time.perf_counter() - started) * 1000)}
    status = "CONSISTENT" if not orphans and not missing else "INCONSISTENT"
    db.add(StorageHealthCheck(kind="reconciliation", provider=R2, status=status, latency_ms=result["latency_ms"],
                              detail=f"{len(orphans)} orphelin(s), {len(missing)} manquant(s)",
                              data={k: result[k] for k in ("objects", "versions", "orphans", "missing")},
                              checked_by=actor_id))
    db.flush()
    return {"status": status, **result}
