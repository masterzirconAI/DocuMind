"""Authentication endpoints. The refresh token lives in an httpOnly, SameSite=strict cookie."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Cookie, Depends, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import Unauthorized, ValidationFailed
from app.database.session import get_db, set_session_tenant
from app.schemas.common import Message
from app.schemas.identity import (
    ApprovalPending,
    ApprovalState,
    ChangePasswordRequest,
    LoginRequest,
    SessionOut,
    SwitchTenantRequest,
    TenantBrief,
    UserOut,
)
from app.security.context import Principal, get_principal, load_permissions
from app.security.crypto import hash_password, validate_password_strength, verify_password
from app.services import approval_service, audit_service, auth_service
from app.services.auth_service import IssuedTokens

router = APIRouter(prefix="/auth", tags=["Authentication"])

REFRESH_COOKIE = "documind_refresh"
APPROVAL_COOKIE = "documind_approval"


def _client(request: Request) -> tuple[str | None, str | None]:
    return (request.client.host if request.client else None), request.headers.get("user-agent")


def _set_cookie(response: Response, token: str) -> None:
    settings = get_settings()
    response.set_cookie(
        REFRESH_COOKIE, token, httponly=True, secure=settings.secure_cookies, samesite="strict",
        max_age=settings.refresh_token_ttl_days * 86400, path=f"{settings.api_prefix}/auth",
    )


def set_approval_cookie(response: Response, token: str) -> None:
    """Ties a sign-in waiting for the phone to the browser that made it: only that browser can finish it."""
    settings = get_settings()
    response.set_cookie(APPROVAL_COOKIE, token, httponly=True, secure=settings.secure_cookies, samesite="strict",
                        max_age=settings.login_approval_ttl_seconds + 30, path=f"{settings.api_prefix}/auth")


def _session_payload(db: Session, issued: IssuedTokens) -> SessionOut:
    from app.security.permissions import PLATFORM_CAPABILITIES

    # Commit *before* answering: the request-scoped session is otherwise committed after the response is sent,
    # and a client that immediately uses the new access token (or rotated refresh token) could find no session
    # yet and be told "session revoked".
    db.commit()
    try:  # opening the site signed in: re-check the OpenRouter keys / free models if older than the interval
        from app.services.openrouter_service import refresh_if_stale

        if refresh_if_stale(db):
            db.commit()
    except Exception:  # noqa: BLE001 - never block a sign-in
        db.rollback()

    memberships = auth_service.active_memberships(db, issued.user.id)
    perms = sorted(load_permissions(db, issued.tenant.id, issued.user.id)) if issued.tenant else []
    role = issued.user.platform_role
    return SessionOut(
        access_token=issued.access_token,
        expires_in=get_settings().access_token_ttl_minutes * 60,
        user=UserOut.model_validate(issued.user),
        tenant=TenantBrief.model_validate(issued.tenant) if issued.tenant else None,
        tenants=[TenantBrief.model_validate(t) for _, t in memberships],
        permissions=perms,
        platform_capabilities=sorted(PLATFORM_CAPABILITIES.get(role.value, set()) if role else set()),
    )


@router.post("/login", response_model=SessionOut, responses={202: {"model": ApprovalPending}})
def login(body: LoginRequest, request: Request, response: Response, db: Session = Depends(get_db, scope="function")) -> Any:
    """200: signed in. 202: the person has the mobile app, the sign-in waits for its approval (see /auth/approval)."""
    set_session_tenant(db, None, bypass_rls=True)
    ip, ua = _client(request)
    user, tenant = auth_service.authenticate(db, email=body.email, password=body.password, tenant_slug=body.tenant_slug,
                                             ip=ip, user_agent=ua)
    if approval_service.required_for(db, user):
        challenge, raw = approval_service.request(db, user, kind="web", via="password", tenant=tenant, ip=ip, user_agent=ua)
        db.commit()
        approval_service.alert_phones(db, challenge)
        waiting = JSONResponse(ApprovalPending(**approval_service.public_view(challenge)).model_dump(mode="json"), status_code=202)
        set_approval_cookie(waiting, raw)
        return waiting
    issued = auth_service.open_session(db, user=user, tenant=tenant, ip=ip, user_agent=ua)
    _set_cookie(response, issued.refresh_token)
    return _session_payload(db, issued)


@router.get("/approval", response_model=ApprovalState)
def approval_status(db: Session = Depends(get_db, scope="function"),
                    token: str | None = Cookie(default=None, alias=APPROVAL_COOKIE)) -> dict:
    """Polled by the login page while the phone decides."""
    set_session_tenant(db, None, bypass_rls=True)
    return approval_service.public_view(approval_service.find(db, token, "web"))


@router.post("/approval/complete", response_model=SessionOut)
def approval_complete(request: Request, response: Response, db: Session = Depends(get_db, scope="function"),
                      token: str | None = Cookie(default=None, alias=APPROVAL_COOKIE)) -> SessionOut:
    set_session_tenant(db, None, bypass_rls=True)
    ip, ua = _client(request)
    challenge, user = approval_service.consume(db, token, "web")
    tenant = auth_service.default_tenant(db, user, challenge.tenant_id)
    issued = auth_service.open_session(db, user=user, tenant=tenant, ip=ip, user_agent=ua,
                                       details={"via": challenge.via, "approved_by_phone": str(challenge.decided_by)})
    response.delete_cookie(APPROVAL_COOKIE, path=f"{get_settings().api_prefix}/auth")
    _set_cookie(response, issued.refresh_token)
    return _session_payload(db, issued)


@router.post("/refresh", response_model=SessionOut)
def refresh(request: Request, response: Response, db: Session = Depends(get_db, scope="function"),
            refresh_token: str | None = Cookie(default=None, alias=REFRESH_COOKIE)) -> SessionOut:
    if not refresh_token:
        raise Unauthorized("No session", code="no_session")
    set_session_tenant(db, None, bypass_rls=True)
    ip, ua = _client(request)
    issued = auth_service.refresh(db, refresh_token=refresh_token, ip=ip, user_agent=ua)
    _set_cookie(response, issued.refresh_token)
    return _session_payload(db, issued)


@router.post("/switch-tenant", response_model=SessionOut)
def switch_tenant(body: SwitchTenantRequest, request: Request, response: Response,
                  principal: Principal = Depends(get_principal), db: Session = Depends(get_db, scope="function")) -> SessionOut:
    set_session_tenant(db, None, bypass_rls=True)
    ip, ua = _client(request)
    issued = auth_service.switch_tenant(db, user=principal.user, session_id=principal.session_id,
                                        tenant_id=body.tenant_id, ip=ip, user_agent=ua)
    _set_cookie(response, issued.refresh_token)
    return _session_payload(db, issued)


@router.post("/logout", response_model=Message)
def logout(response: Response, principal: Principal = Depends(get_principal), db: Session = Depends(get_db, scope="function")) -> Message:
    set_session_tenant(db, None, bypass_rls=True)
    auth_service.logout(db, session_id=principal.session_id)
    audit_service.record(db, action="auth.logout", tenant_id=principal.tenant.id if principal.tenant else None,
                         actor_user_id=principal.user.id, actor_email=principal.user.email, ip_address=principal.ip)
    response.delete_cookie(REFRESH_COOKIE, path=f"{get_settings().api_prefix}/auth")
    return Message(message="Logged out")


@router.get("/me", response_model=UserOut)
def me(principal: Principal = Depends(get_principal)) -> UserOut:
    return UserOut.model_validate(principal.user)


@router.post("/change-password", response_model=Message)
def change_password(body: ChangePasswordRequest, principal: Principal = Depends(get_principal),
                    db: Session = Depends(get_db, scope="function")) -> Message:
    from datetime import UTC, datetime

    user = principal.user
    if not verify_password(body.current_password, user.password_hash):
        raise ValidationFailed("Current password is incorrect", code="invalid_password")
    validate_password_strength(body.new_password)
    set_session_tenant(db, None, bypass_rls=True)
    user = db.merge(user)
    user.password_hash = hash_password(body.new_password)
    user.password_changed_at = datetime.now(UTC)
    user.must_change_password = False
    audit_service.record(db, action="auth.password_changed", tenant_id=principal.tenant.id if principal.tenant else None,
                         actor_user_id=user.id, actor_email=user.email, ip_address=principal.ip)
    return Message(message="Password updated")


# ------------------------------------------------------------------ invitations & password reset (public)
class TokenPassword(BaseModel):
    token: str = Field(min_length=20, max_length=200)
    password: str = Field(min_length=1, max_length=200)


class ForgotIn(BaseModel):
    email: str = Field(min_length=3, max_length=320)


@router.get("/tokens/{token}")
def check_token(token: str, request: Request, db: Session = Depends(get_db, scope="function")) -> dict[str, str]:
    from app.core.rate_limit import hit
    from app.models import User
    from app.services import token_service

    hit(f"token-check:{_client(request)[0]}", 30)
    set_session_tenant(db, None, bypass_rls=True)
    t = token_service.peek(db, token)
    user = db.get(User, t.user_id)
    return {"purpose": t.purpose, "email": user.email if user else "", "full_name": user.full_name if user else ""}


@router.post("/tokens/accept", response_model=Message)
def accept_token(body: TokenPassword, request: Request, db: Session = Depends(get_db, scope="function")) -> Message:
    from app.core.rate_limit import hit
    from app.services import token_service

    hit(f"token-accept:{_client(request)[0]}", 10)
    set_session_tenant(db, None, bypass_rls=True)
    user = token_service.consume(db, body.token, body.password)
    audit_service.record(db, action="auth.password_set_from_link", tenant_id=None, actor_user_id=user.id,
                         actor_email=user.email, resource_type="user", resource_id=user.id)
    db.commit()
    return Message(message="Password set — you can now sign in")


@router.post("/forgot-password", response_model=Message)
def forgot_password(body: ForgotIn, request: Request, db: Session = Depends(get_db, scope="function")) -> Message:
    from app.core.rate_limit import hit
    from app.services import token_service

    hit(f"forgot:{_client(request)[0]}", 5)
    set_session_tenant(db, None, bypass_rls=True)
    token_service.send_reset(db, body.email)
    db.commit()
    return Message(message="If an account exists for this address, an e-mail has been sent")


class DemoSignupIn(BaseModel):
    full_name: str = Field(min_length=2, max_length=200)
    email: EmailStr
    organisation: str = Field(min_length=2, max_length=200)
    password: str = Field(min_length=8, max_length=200)
    accept_terms: bool


@router.get("/demo")
def demo_info() -> dict[str, object]:
    """Public: whether the login page may offer a free demo, and for how long."""
    s = get_settings()
    return {"enabled": s.demo_signup_enabled, "days": s.demo_trial_days}


class DemoCheckIn(BaseModel):
    email: EmailStr
    organisation: str | None = Field(default=None, max_length=200)


@router.post("/demo-check")
def demo_check(body: DemoCheckIn, request: Request, db: Session = Depends(get_db, scope="function")) -> dict:
    """Public: before creating a demo — is the address free, did the company (same pro domain) already have one?"""
    from app.core.rate_limit import hit
    from app.services import demo_service

    ip, _ = _client(request)
    hit(f"demo_check:ip:{ip}", 60, window_seconds=3600)
    set_session_tenant(db, None, bypass_rls=True)
    return demo_service.check(db, email=str(body.email), organisation=body.organisation)


class DemoExtendIn(BaseModel):
    email: EmailStr


@router.post("/demo-extend")
def demo_extend(body: DemoExtendIn, request: Request, db: Session = Depends(get_db, scope="function")) -> dict:
    """Public: prolong the company's demo by 3 days (once). Gives no access; the administrators are told."""
    from app.services import demo_service

    set_session_tenant(db, None, bypass_rls=True)
    ip, ua = _client(request)
    tenant = demo_service.extend_by_colleague(db, email=str(body.email), ip=ip)
    audit_service.record(db, action="auth.demo_extended_by_colleague", tenant_id=tenant.id, actor_user_id=None,
                         actor_email=str(body.email).lower(), ip_address=ip, user_agent=ua,
                         details={"trial_ends_at": tenant.trial_ends_at.isoformat() if tenant.trial_ends_at else None})
    return {"organisation": tenant.name, "trial_ends_at": tenant.trial_ends_at.isoformat() if tenant.trial_ends_at else None}


@router.post("/demo-signup", response_model=SessionOut, status_code=201)
def demo_signup(body: DemoSignupIn, request: Request, response: Response, db: Session = Depends(get_db, scope="function")) -> SessionOut:
    """Public: create a demo organisation with the visitor as its administrator, then sign them in."""
    from app.services import demo_service
    from app.services.notification_service import email_configured

    if not body.accept_terms:
        raise ValidationFailed("You must accept the terms to start a demo", code="terms_required")
    set_session_tenant(db, None, bypass_rls=True)
    ip, ua = _client(request)
    tenant, user = demo_service.signup(db, full_name=body.full_name, email=str(body.email),
                                       organisation=body.organisation, password=body.password, ip=ip)
    audit_service.record(db, action="auth.demo_signup", tenant_id=tenant.id, actor_user_id=user.id,
                         actor_email=user.email, ip_address=ip, user_agent=ua,
                         details={"slug": tenant.slug, "trial_ends_at": tenant.trial_ends_at.isoformat()
                                  if tenant.trial_ends_at else None})
    issued = auth_service.login(db, email=user.email, password=body.password, tenant_slug=tenant.slug,
                                ip=ip, user_agent=ua)
    if email_configured():
        from app.workers.celery_app import enqueue_email

        enqueue_email(user.email, "Votre démo gratuite Filewit AI est prête", demo_service.welcome_text(tenant, user),
                      tenant_id=tenant.id)
    _set_cookie(response, issued.refresh_token)
    return _session_payload(db, issued)
