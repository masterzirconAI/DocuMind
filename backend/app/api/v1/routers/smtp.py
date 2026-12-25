"""Pilot: outgoing e-mail (SMTP) settings, applied to the next e-mail without restarting anything."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.orm import Session

from app.core.rate_limit import hit
from app.database.session import get_db, set_session_tenant
from app.security.context import Principal, require_platform
from app.services import smtp_service

router = APIRouter(prefix="/platform/smtp", tags=["Pilot"])


class SmtpIn(BaseModel):
    enabled: bool = False
    host: str | None = Field(default=None, max_length=253)
    port: int = Field(default=587, ge=1, le=65535)
    username: str | None = Field(default=None, max_length=320)
    password: str | None = Field(default=None, max_length=500)
    clear_password: bool = False
    security: Literal["starttls", "ssl", "none"] = "starttls"
    from_name: str | None = Field(default=None, max_length=120)
    from_email: str | None = Field(default=None, max_length=320)
    reply_to: str | None = Field(default=None, max_length=320)


class TestIn(BaseModel):
    to: EmailStr


@router.get("")
def get_smtp(_: Principal = Depends(require_platform("platform:read")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    set_session_tenant(db, None, bypass_rls=True)
    return smtp_service.view(db)


@router.put("")
def put_smtp(body: SmtpIn, p: Principal = Depends(require_platform("platform:administer")),
             db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    set_session_tenant(db, None, bypass_rls=True)
    out = smtp_service.save(db, data=body.model_dump(), actor_id=p.user.id)
    p.audit(db, "platform.smtp_configured", tenant_id=None, resource_type="system_setting",
            details={"enabled": body.enabled, "host": body.host, "port": body.port, "security": body.security,
                     "password_changed": bool(body.password) or body.clear_password})
    return out


@router.post("/test")
def test_smtp(body: TestIn, p: Principal = Depends(require_platform("platform:administer")),
              db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    hit(f"smtp_test:{p.user.id}", 10)
    set_session_tenant(db, None, bypass_rls=True)
    result = smtp_service.send_test(db, str(body.to))
    p.audit(db, "platform.smtp_tested", tenant_id=None, resource_type="system_setting",
            outcome="success" if result["ok"] else "failure", details={"to_domain": str(body.to).split("@")[-1]})
    return result
