"""E-mail identity of an organisation (display name, reply-to, logo): its administrator or the Pilot."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, File, UploadFile
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.errors import NotFound
from app.database.session import get_db, set_session_tenant
from app.models import Tenant
from app.security.context import Principal, require, require_platform
from app.services import email_branding

router = APIRouter(tags=["Branding"])
ADMIN = "tenant_settings:administer"


class IdentityIn(BaseModel):
    sender_name: str | None = Field(default=None, max_length=80)
    reply_to: str | None = Field(default=None, max_length=320)


async def _read(file: UploadFile) -> bytes:
    return await file.read(email_branding.MAX_LOGO_BYTES + 1)


def _pilot(db: Session, tenant_id: uuid.UUID) -> uuid.UUID:
    set_session_tenant(db, None, bypass_rls=True)
    if db.get(Tenant, tenant_id) is None:
        raise NotFound("Tenant not found")
    return tenant_id


# ------------------------------------------------------------------ tenant administrator
@router.get("/tenant/branding")
def get_mine(p: Principal = Depends(require(ADMIN)), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    return email_branding.view(db, p.tenant_id)


@router.put("/tenant/branding")
def put_mine(body: IdentityIn, p: Principal = Depends(require(ADMIN)), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    out = email_branding.save_identity(db, p.tenant_id, sender_name=body.sender_name, reply_to=body.reply_to)
    p.audit(db, "tenant.email_identity_changed", resource_type="tenant", resource_id=p.tenant_id,
            details={"sender_name": body.sender_name, "reply_to": body.reply_to})
    return out


@router.post("/tenant/branding/logo")
async def logo_mine(file: UploadFile = File(...), p: Principal = Depends(require(ADMIN)), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    out = email_branding.save_logo(db, p.tenant_id, await _read(file))
    p.audit(db, "tenant.email_logo_changed", resource_type="tenant", resource_id=p.tenant_id)
    return out


@router.delete("/tenant/branding/logo")
def unlogo_mine(p: Principal = Depends(require(ADMIN)), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    out = email_branding.clear_logo(db, p.tenant_id)
    p.audit(db, "tenant.email_logo_removed", resource_type="tenant", resource_id=p.tenant_id)
    return out


@router.get("/tenant/branding/preview", response_class=HTMLResponse)
def preview_mine(p: Principal = Depends(require(ADMIN)), db: Session = Depends(get_db, scope="function")) -> HTMLResponse:
    return HTMLResponse(email_branding.preview(db, p.tenant_id), headers={"Content-Security-Policy": "default-src 'none'; img-src data:; style-src 'unsafe-inline'"})


# ------------------------------------------------------------------ Pilot
@router.get("/platform/tenants/{tenant_id}/branding")
def get_pilot(tenant_id: uuid.UUID, _: Principal = Depends(require_platform("platform:read")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    return email_branding.view(db, _pilot(db, tenant_id))


@router.put("/platform/tenants/{tenant_id}/branding")
def put_pilot(tenant_id: uuid.UUID, body: IdentityIn, p: Principal = Depends(require_platform("platform:administer")),
              db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    out = email_branding.save_identity(db, _pilot(db, tenant_id), sender_name=body.sender_name, reply_to=body.reply_to)
    p.audit(db, "platform.tenant_email_identity_changed", tenant_id=None, resource_type="tenant", resource_id=tenant_id,
            details={"sender_name": body.sender_name, "reply_to": body.reply_to})
    return out


@router.post("/platform/tenants/{tenant_id}/branding/logo")
async def logo_pilot(tenant_id: uuid.UUID, file: UploadFile = File(...), p: Principal = Depends(require_platform("platform:administer")),
                     db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    out = email_branding.save_logo(db, _pilot(db, tenant_id), await _read(file))
    p.audit(db, "platform.tenant_email_logo_changed", tenant_id=None, resource_type="tenant", resource_id=tenant_id)
    return out


@router.delete("/platform/tenants/{tenant_id}/branding/logo")
def unlogo_pilot(tenant_id: uuid.UUID, p: Principal = Depends(require_platform("platform:administer")),
                 db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    out = email_branding.clear_logo(db, _pilot(db, tenant_id))
    p.audit(db, "platform.tenant_email_logo_removed", tenant_id=None, resource_type="tenant", resource_id=tenant_id)
    return out


@router.get("/platform/tenants/{tenant_id}/branding/preview", response_class=HTMLResponse)
def preview_pilot(tenant_id: uuid.UUID, _: Principal = Depends(require_platform("platform:read")),
                  db: Session = Depends(get_db, scope="function")) -> HTMLResponse:
    return HTMLResponse(email_branding.preview(db, _pilot(db, tenant_id)), headers={"Content-Security-Policy": "default-src 'none'; img-src data:; style-src 'unsafe-inline'"})
