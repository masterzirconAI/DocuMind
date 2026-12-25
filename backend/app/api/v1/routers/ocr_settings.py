"""Pilot: OCR engine per platform and per tenant (default: bundled Tesseract, switchable to a cloud or custom API)."""

from __future__ import annotations

import uuid
from typing import Any, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import NotFound, ValidationFailed
from app.core.rate_limit import hit
from app.database.session import get_db, set_session_tenant
from app.models import Tenant
from app.security.context import Principal, require_platform
from app.services import ocr_config_service as svc

router = APIRouter(prefix="/platform/ocr", tags=["Pilot"])
ProviderId = Literal["tesseract", "ocr_space", "azure_di", "google_vision", "custom_http"]


class OcrIn(BaseModel):
    provider: ProviderId = "tesseract"
    languages: str = Field(default="fra+eng", pattern=r"^[a-z]{3}(\+[a-z]{3}){0,5}$")
    auto_all: bool = True
    fallback: bool = True
    settings: dict[str, Any] = Field(default_factory=dict)
    secret: str | None = Field(default=None, max_length=2000)
    clear_secret: bool = False


def _bypass(db: Session) -> None:
    set_session_tenant(db, None, bypass_rls=True)


def _tenant(db: Session, tenant_id: uuid.UUID) -> Tenant:
    _bypass(db)
    t = db.get(Tenant, tenant_id)
    if t is None:
        raise NotFound("Tenant not found")
    return t


def _checked(body: OcrIn, previous: dict[str, Any] | None) -> dict[str, Any]:
    """Validate, then require a successful live test for any engine other than the bundled one."""
    cfg = svc.prepare(body.model_dump(), previous)
    result = svc.run_test(cfg)
    if cfg["provider"] != "tesseract" and result["status"] != "ok":
        raise ValidationFailed(f"Test du fournisseur échoué : {result.get('detail') or 'erreur'}", code="ocr_test_failed", details=result)
    return svc.stamp_test(cfg, result)


@router.get("")
def overview(_: Principal = Depends(require_platform("platform:read")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    _bypass(db)
    tenants = []
    for t in db.scalars(select(Tenant).order_by(Tenant.name)):
        o = svc.tenant_override(db, t.id)
        eff = {**svc.platform_default(db), **(o or {})}
        tenants.append({"id": str(t.id), "name": t.name, "slug": t.slug, "override": svc.public(o),
                        "effective_provider": eff["provider"], "auto_all": eff.get("auto_all", True), "usage": svc.usage(db, t.id)})
    return {"default": svc.public(svc.platform_default(db)), "providers": svc.PROVIDERS, "tenants": tenants}


@router.put("/default")
def put_default(body: OcrIn, p: Principal = Depends(require_platform("platform:administer")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    _bypass(db)
    cfg = _checked(body, svc._get_system(db))
    svc.save_default(db, cfg)
    p.audit(db, "platform.ocr.default", resource_type="system", resource_id=None, details={"provider": cfg["provider"], "auto_all": cfg["auto_all"]})
    db.commit()
    return svc.public(cfg) or {}


@router.post("/test")
def test(body: OcrIn, tenant_id: uuid.UUID | None = None, p: Principal = Depends(require_platform("platform:administer")),
         db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    hit(f"ocr-test:{p.user.id}", limit=20, window_seconds=600)
    _bypass(db)
    previous = svc.tenant_override(db, tenant_id) if tenant_id else svc._get_system(db)
    return svc.run_test(svc.prepare(body.model_dump(), previous))


@router.get("/tenants/{tenant_id}")
def get_tenant(tenant_id: uuid.UUID, _: Principal = Depends(require_platform("platform:read")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    t = _tenant(db, tenant_id)
    o = svc.tenant_override(db, t.id)
    return {"tenant": {"id": str(t.id), "name": t.name}, "override": svc.public(o), "default": svc.public(svc.platform_default(db)),
            "providers": svc.PROVIDERS, "usage": svc.usage(db, t.id)}


@router.put("/tenants/{tenant_id}")
def put_tenant(tenant_id: uuid.UUID, body: OcrIn, p: Principal = Depends(require_platform("platform:administer")),
               db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    t = _tenant(db, tenant_id)
    cfg = _checked(body, svc.tenant_override(db, t.id))
    svc.save_tenant(db, t.id, cfg)
    p.audit(db, "platform.ocr.tenant", resource_type="tenant", resource_id=t.id, details={"provider": cfg["provider"], "auto_all": cfg["auto_all"]})
    db.commit()
    return svc.public(cfg) or {}


@router.delete("/tenants/{tenant_id}")
def reset_tenant(tenant_id: uuid.UUID, p: Principal = Depends(require_platform("platform:administer")), db: Session = Depends(get_db, scope="function")) -> dict[str, bool]:
    t = _tenant(db, tenant_id)
    svc.save_tenant(db, t.id, None)
    p.audit(db, "platform.ocr.tenant_reset", resource_type="tenant", resource_id=t.id, details={})
    db.commit()
    return {"ok": True}
