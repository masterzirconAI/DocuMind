"""Pilot · Infrastructure & storage: database health and Cloudflare R2 configuration (platform administrators)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.session import get_db, set_session_tenant
from app.security.context import Principal, require_platform
from app.services import infrastructure_service as infra

router = APIRouter(prefix="/platform/infrastructure", tags=["Infrastructure & storage"])
ADMIN = require_platform("platform:administer")


def _db(db: Session) -> Session:
    set_session_tenant(db, None, bypass_rls=True)
    return db


class StorageConfigIn(BaseModel):
    account_id: str | None = Field(default=None, max_length=64, pattern=r"^[A-Za-z0-9]*$")
    endpoint_url: str | None = Field(default=None, max_length=300)
    bucket: str = Field(min_length=3, max_length=63, pattern=r"^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$")
    region: str = Field(default="auto", max_length=40, pattern=r"^[a-z0-9-]+$")
    # Write-only: leave empty to keep the stored value (credential rotation needs no deployment).
    access_key_id: str | None = Field(default=None, max_length=128)
    secret_access_key: str | None = Field(default=None, max_length=256)


class TestIn(BaseModel):
    write_test: bool = True


@router.get("/database-health")
def database_health_status(_: Principal = Depends(ADMIN), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    history = infra.last_checks(_db(db), "database")
    return {"last": history[0] if history else None, "history": history}


@router.post("/database-health/test")
def database_health_test(p: Principal = Depends(ADMIN), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    result = infra.database_health(_db(db), actor_id=p.user.id)
    p.audit(db, "platform.database_health_checked", details={"status": result["status"],
                                                             "error_code": result.get("error_code")})
    return result


@router.get("/storage/config")
def storage_config(_: Principal = Depends(ADMIN), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    out = infra.config_out(infra.get_config(_db(db)))
    out["history"] = infra.last_checks(db, "storage", 5)
    out["reconciliation"] = (infra.last_checks(db, "reconciliation", 1) or [None])[0]
    from app.core.config import get_settings

    out["default_provider"] = get_settings().storage_provider
    return out


@router.put("/storage/config")
def save_storage_config(body: StorageConfigIn, p: Principal = Depends(ADMIN), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    row = infra.save_config(_db(db), actor_id=p.user.id, account_id=body.account_id, endpoint_url=body.endpoint_url,
                            bucket=body.bucket, region=body.region, access_key_id=body.access_key_id,
                            secret_access_key=body.secret_access_key)
    p.audit(db, "platform.storage_config_saved", details={
        "provider": "r2", "bucket": row.bucket, "credentials_rotated": bool(body.access_key_id or body.secret_access_key)})
    return infra.config_out(row)


@router.post("/storage/test-connection")
def storage_test(body: TestIn, p: Principal = Depends(ADMIN), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    result = infra.test_connection(_db(db), actor_id=p.user.id, write_test=body.write_test)
    p.audit(db, "platform.storage_tested", details={"status": result["status"], "write_test": body.write_test})
    return {**result, "config": infra.config_out(infra.get_config(db))}


@router.post("/storage/enable")
def storage_enable(p: Principal = Depends(ADMIN), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    row = infra.set_enabled(_db(db), True)
    p.audit(db, "platform.storage_enabled", details={"provider": "r2", "bucket": row.bucket})
    return infra.config_out(row)


@router.post("/storage/disable")
def storage_disable(p: Principal = Depends(ADMIN), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    row = infra.set_enabled(_db(db), False)
    p.audit(db, "platform.storage_disabled", details={"provider": "r2"})
    return infra.config_out(row)


@router.post("/storage/reconcile")
def storage_reconcile(p: Principal = Depends(ADMIN), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    result = infra.reconcile(_db(db), actor_id=p.user.id)
    p.audit(db, "platform.storage_reconciled", details={k: result[k] for k in ("status", "orphans", "missing")})
    return result


@router.get("/storage/operations")
def storage_operations(status: str | None = None, _: Principal = Depends(ADMIN),
                       db: Session = Depends(get_db, scope="function")) -> list[dict[str, Any]]:
    from app.models import StorageOperation, Tenant

    q = (select(StorageOperation, Tenant.name).join(Tenant, Tenant.id == StorageOperation.tenant_id)
         .order_by(StorageOperation.created_at.desc()).limit(100))
    if status:
        q = q.where(StorageOperation.status == status)
    return [{"id": str(o.id), "tenant": name, "operation": o.operation, "provider": o.provider, "status": o.status,
             "document_id": str(o.document_id) if o.document_id else None, "version": o.version_number,
             "size": o.size, "error": o.error, "created_at": o.created_at, "finished_at": o.finished_at}
            for o, name in _db(db).execute(q)]


@router.get("/storage/browse")
def storage_browse(prefix: str = Query(default="", max_length=500), token: str | None = Query(default=None, max_length=2000),
                   p: Principal = Depends(ADMIN), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    """Browse the platform bucket one level at a time (read only)."""
    out = infra.browse(_db(db), prefix, token)
    p.audit(db, "storage.browse", resource_type="platform", details={"prefix": prefix})
    db.commit()
    return out


@router.get("/storage/object")
def storage_object(key: str = Query(min_length=1, max_length=1000), p: Principal = Depends(ADMIN),
                   db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    """Details of one stored object and a download link valid two minutes (audited)."""
    out = infra.object_link(_db(db), key)
    p.audit(db, "storage.object_download_link", resource_type="platform", details={"key": key, "size": out.get("size")})
    db.commit()
    return out
