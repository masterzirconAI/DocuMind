"""Authentication: login, refresh-token rotation, logout, tenant switching."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import Forbidden, Unauthorized
from app.core.rate_limit import hit
from app.models import MembershipStatus, MobileDevice, Tenant, TenantStatus, User, UserSession, UserTenant
from app.security.crypto import create_access_token, new_refresh_token, sha256_hex, verify_password
from app.services import audit_service


@dataclass
class IssuedTokens:
    access_token: str
    refresh_token: str
    session: UserSession
    user: User
    tenant: Tenant | None


def active_memberships(db: Session, user_id: uuid.UUID) -> list[tuple[UserTenant, Tenant]]:
    """Active memberships in active organisations; a demo whose trial is over no longer counts."""
    rows = db.execute(
        select(UserTenant, Tenant)
        .join(Tenant, Tenant.id == UserTenant.tenant_id)
        .where(
            UserTenant.user_id == user_id,
            UserTenant.status == MembershipStatus.active,
            Tenant.status == TenantStatus.active,
        )
        .order_by(Tenant.name)
    ).all()
    return [(m, t) for m, t in rows if not t.trial_expired]


def _expired_demo(db: Session, user_id: uuid.UUID) -> Tenant | None:
    rows = db.execute(
        select(Tenant).join(UserTenant, UserTenant.tenant_id == Tenant.id)
        .where(UserTenant.user_id == user_id, UserTenant.status == MembershipStatus.active,
               Tenant.status == TenantStatus.active, Tenant.trial_ends_at.is_not(None))
    ).scalars().all()
    return next((t for t in rows if t.trial_expired), None)


def _pick_tenant(db: Session, user: User, tenant_slug: str | None) -> Tenant | None:
    memberships = active_memberships(db, user.id)
    if tenant_slug:
        for _, tenant in memberships:
            if tenant.slug == tenant_slug.lower():
                return tenant
        raise Forbidden("No access to this organisation", code="tenant_access_denied")
    if memberships:
        return memberships[0][1]
    if user.platform_role is None and _expired_demo(db, user.id) is not None:
        raise Forbidden("Your free demo period is over", code="demo_expired")
    if user.platform_role is None:
        raise Forbidden("Your account is not attached to any active organisation", code="no_tenant")
    return None  # platform staff without tenant membership


def authenticate(
    db: Session, *, email: str, password: str, tenant_slug: str | None, ip: str | None, user_agent: str | None
) -> tuple[User, Tenant | None]:
    """Check the password and the right to enter, without opening a session.

    Must be called with a bypass-RLS session (identity is cross-tenant)."""
    settings = get_settings()
    email = email.strip().lower()
    hit(f"login:ip:{ip}", settings.login_rate_limit_per_minute * 3)
    hit(f"login:email:{email}", settings.login_rate_limit_per_minute)

    user = db.scalar(select(User).where(User.email == email))
    now = datetime.now(UTC)
    if user is not None and user.locked_until is not None and user.locked_until > now:
        audit_service.record(db, action="auth.login", tenant_id=None, actor_email=email, outcome="failure",
                             ip_address=ip, user_agent=user_agent, details={"reason": "account_locked"})
        db.commit()
        raise Forbidden("Account temporarily locked after too many attempts", code="account_locked",
                        details={"locked_until": user.locked_until.isoformat()})
    if not verify_password(password, user.password_hash if user else None) or user is None or not user.is_active:
        details: dict[str, object] = {"reason": "invalid_credentials"}
        if user is not None and user.is_active and user.password_hash:
            user.failed_login_count = (user.failed_login_count or 0) + 1
            if user.failed_login_count >= settings.login_lockout_threshold:
                user.locked_until = now + timedelta(minutes=settings.login_lockout_minutes)
                user.failed_login_count = 0
                details["locked_until"] = user.locked_until.isoformat()
        audit_service.record(db, action="auth.login", tenant_id=None, actor_email=email, outcome="failure",
                             ip_address=ip, user_agent=user_agent, details=details)
        db.commit()  # keep the failed-attempt trail even though the request fails
        raise Unauthorized("Invalid email or password", code="invalid_credentials")
    user.failed_login_count, user.locked_until = 0, None
    from app.services import sso_service

    required = sso_service.enforced_for(db, user)
    if required:
        raise Forbidden("Your organisation requires signing in with " + " / ".join(p.title() for p in required),
                        code="sso_required", details={"providers": required})

    return user, _pick_tenant(db, user, tenant_slug)


def login(
    db: Session, *, email: str, password: str, tenant_slug: str | None, ip: str | None, user_agent: str | None
) -> IssuedTokens:
    """Password check and session in one step: only for an account that cannot have an enrolled phone yet."""
    user, tenant = authenticate(db, email=email, password=password, tenant_slug=tenant_slug, ip=ip, user_agent=user_agent)
    return open_session(db, user=user, tenant=tenant, ip=ip, user_agent=user_agent)


def default_tenant(db: Session, user: User, preferred: uuid.UUID | None = None) -> Tenant | None:
    """The preferred organisation when still accessible, else the first one (raises when there is none)."""
    if preferred is not None:
        for _, tenant in active_memberships(db, user.id):
            if tenant.id == preferred:
                return tenant
    return _pick_tenant(db, user, None)


def open_session(db: Session, *, user: User, tenant: Tenant | None, ip: str | None, user_agent: str | None,
                 device_id: uuid.UUID | None = None, details: dict[str, object] | None = None) -> IssuedTokens:
    """Session for a person whose sign-in is complete (password or external provider, and approval when needed)."""
    issued = _issue(db, user, tenant, ip, user_agent, device_id)
    user.last_login_at = datetime.now(UTC)
    extra = {"details": details} if details else {}
    audit_service.record(db, action="auth.login", tenant_id=tenant.id if tenant else None, actor_user_id=user.id,
                         actor_email=user.email, ip_address=ip, user_agent=user_agent, **extra)  # type: ignore[arg-type]
    return issued


def _issue(db: Session, user: User, tenant: Tenant | None, ip: str | None, user_agent: str | None,
           device_id: uuid.UUID | None = None) -> IssuedTokens:
    settings = get_settings()
    token, token_hash = new_refresh_token()
    session = UserSession(
        user_id=user.id,
        tenant_id=tenant.id if tenant else None,
        token_hash=token_hash,
        expires_at=datetime.now(UTC) + timedelta(
            days=settings.mobile_session_ttl_days if device_id else settings.refresh_token_ttl_days),
        device_id=device_id,
        ip_address=ip,
        user_agent=(user_agent or "")[:400] or None,
    )
    db.add(session)
    db.flush()
    access = create_access_token(user.id, tenant.id if tenant else None, session.id)
    return IssuedTokens(access_token=access, refresh_token=token, session=session, user=user, tenant=tenant)


REFRESH_REUSE_GRACE = timedelta(seconds=30)


def refresh(db: Session, *, refresh_token: str, ip: str | None, user_agent: str | None) -> IssuedTokens:
    """Rotate a refresh token. Re-use of a revoked token revokes all of the user's sessions."""
    session = db.scalar(select(UserSession).where(UserSession.token_hash == sha256_hex(refresh_token)))
    if session is None or session.device_id is not None:  # the app's sessions never become browser cookies
        raise Unauthorized("Invalid refresh token", code="invalid_refresh")
    now = datetime.now(UTC)
    if session.revoked_at is not None and now - session.revoked_at < REFRESH_REUSE_GRACE:
        # Benign race: two tabs refreshing together, or a reload that dropped the rotated cookie. The browser
        # already holds (or is receiving) the newer token: refuse this one without punishing the user.
        raise Unauthorized("Refresh token already rotated", code="refresh_superseded")
    if session.revoked_at is not None:
        # Token replay → likely theft: kill every active session of this user.
        for s in db.scalars(select(UserSession).where(UserSession.user_id == session.user_id,
                                                      UserSession.revoked_at.is_(None))):
            s.revoked_at = now
        audit_service.record(db, action="auth.refresh_reuse_detected", tenant_id=session.tenant_id,
                             actor_user_id=session.user_id, outcome="failure", ip_address=ip)
        db.commit()  # revocations must persist even though the request fails
        raise Unauthorized("Refresh token reuse detected", code="refresh_reuse")
    if session.expires_at < now:
        raise Unauthorized("Session expired", code="session_expired")
    user = db.get(User, session.user_id)
    if user is None or not user.is_active:
        raise Unauthorized("User inactive")
    tenant: Tenant | None = None
    if session.tenant_id:
        valid = {t.id: t for _, t in active_memberships(db, user.id)}
        tenant = valid.get(session.tenant_id)
        if tenant is None:
            raise Forbidden("No access to this tenant anymore", code="tenant_access_denied")
    session.revoked_at = now
    return _issue(db, user, tenant, ip, user_agent)


def switch_tenant(db: Session, *, user: User, session_id: uuid.UUID, tenant_id: uuid.UUID,
                  ip: str | None, user_agent: str | None) -> IssuedTokens:
    valid = {t.id: t for _, t in active_memberships(db, user.id)}
    tenant = valid.get(tenant_id)
    if tenant is None:
        raise Forbidden("No access to this tenant", code="tenant_access_denied")
    old = db.get(UserSession, session_id)
    if old is not None and old.device_id is not None:
        raise Forbidden("Use the mobile endpoint to change organisation", code="mobile_session")
    if old is not None:
        old.revoked_at = datetime.now(UTC)
    issued = _issue(db, user, tenant, ip, user_agent)
    audit_service.record(db, action="auth.switch_tenant", tenant_id=tenant.id, actor_user_id=user.id,
                         actor_email=user.email, ip_address=ip)
    return issued


def logout(db: Session, *, session_id: uuid.UUID) -> None:
    session = db.get(UserSession, session_id)
    if session is not None and session.revoked_at is None:
        session.revoked_at = datetime.now(UTC)


# ------------------------------------------------------------------ mobile app
def mobile_refresh(db: Session, *, refresh_token: str, ip: str | None, tenant_id: uuid.UUID | None = None) -> IssuedTokens:
    """New access token for the app, optionally in another organisation. The refresh token is not rotated: it sits in
    the phone's secure storage, and a reply lost on a mobile network must not sign the person out (or look like theft).
    Removing the phone, or closing the session, makes it useless at once."""
    session = db.scalar(select(UserSession).where(UserSession.token_hash == sha256_hex(refresh_token),
                                                  UserSession.device_id.is_not(None)))
    now = datetime.now(UTC)
    if session is None or session.revoked_at is not None or session.expires_at < now:
        raise Unauthorized("Session expired", code="session_expired")
    user = db.get(User, session.user_id)
    device = db.get(MobileDevice, session.device_id)
    if user is None or not user.is_active or device is None or device.revoked_at is not None:
        raise Unauthorized("Session expired", code="session_expired")
    if tenant_id is not None:
        tenant = {t.id: t for _, t in active_memberships(db, user.id)}.get(tenant_id)
        if tenant is None:
            raise Forbidden("No access to this tenant", code="tenant_access_denied")
        audit_service.record(db, action="auth.switch_tenant", tenant_id=tenant.id, actor_user_id=user.id,
                             actor_email=user.email, ip_address=ip)
    else:
        tenant = default_tenant(db, user, session.tenant_id)
    session.tenant_id = tenant.id if tenant else None
    session.expires_at = now + timedelta(days=get_settings().mobile_session_ttl_days)
    session.ip_address = ip
    device.last_seen_at = now
    db.flush()
    access = create_access_token(user.id, session.tenant_id, session.id)
    return IssuedTokens(access_token=access, refresh_token=refresh_token, session=session, user=user, tenant=tenant)
