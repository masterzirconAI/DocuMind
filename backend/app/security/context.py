"""Request security context: authenticated user, verified active tenant, effective permissions.

The active tenant is taken from the signed access token and *re-verified*
against an active membership on every request. A tenant id sent by the client
(header, body or query) is never trusted.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass, field

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import Forbidden, Unauthorized
from app.core.logging import tenant_id_var
from app.database.session import get_db, set_session_tenant
from app.models import (
    MembershipStatus,
    RolePermission,
    Tenant,
    TenantStatus,
    User,
    UserRole,
    UserSession,
    UserTenant,
)
from app.security.crypto import decode_access_token
from app.security.permissions import PLATFORM_CAPABILITIES
from app.services import audit_service

_bearer = HTTPBearer(auto_error=False)


@dataclass
class Principal:
    user: User
    session_id: uuid.UUID
    tenant: Tenant | None
    permissions: set[str] = field(default_factory=set)
    ip: str | None = None
    user_agent: str | None = None
    api_key_id: uuid.UUID | None = None  # set when the request is authenticated with a public API key
    service_id: uuid.UUID | None = None
    supervising: bool = False  # Pilot viewing a tenant through the admin's eyes (read-only)

    @property
    def tenant_id(self) -> uuid.UUID:
        if self.tenant is None:
            raise Forbidden("No active tenant for this session", code="no_tenant")
        return self.tenant.id

    @property
    def platform_capabilities(self) -> set[str]:
        role = self.user.platform_role
        return PLATFORM_CAPABILITIES.get(role.value, set()) if role else set()

    def can(self, permission: str) -> bool:
        return permission in self.permissions

    def audit(self, db: Session, action: str, **kwargs: object) -> None:
        audit_service.record(
            db,
            action=action,
            tenant_id=kwargs.pop("tenant_id", self.tenant.id if self.tenant else None),  # type: ignore[arg-type]
            actor_user_id=self.user.id,
            actor_email=self.user.email,
            ip_address=self.ip,
            user_agent=self.user_agent,
            **self._with_key(kwargs),  # type: ignore[arg-type]
        )

    def _with_key(self, kwargs: dict) -> dict:
        if self.api_key_id is not None:
            kwargs["details"] = {**(kwargs.get("details") or {}), "via_api_key": str(self.api_key_id)}  # type: ignore[dict-item]
        return kwargs


SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
SUPERVISION_ROLE = "tenant_admin"


def supervision_permissions(db: Session, tenant_id: uuid.UUID) -> set[str]:
    """What the organisation's administrator role can see; the Pilot borrows it read-only."""
    from app.models import Role

    return set(db.scalars(select(RolePermission.permission_code).join(Role, Role.id == RolePermission.role_id)
                          .where(Role.tenant_id == tenant_id, Role.code == SUPERVISION_ROLE)))


def load_permissions(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID) -> set[str]:
    rows = db.scalars(
        select(RolePermission.permission_code)
        .join(UserRole, UserRole.role_id == RolePermission.role_id)
        .where(UserRole.user_id == user_id, UserRole.tenant_id == tenant_id)
    ).all()
    return set(rows)


API_KEY_PREFIX = "dmk_"


def _api_key_principal(request: Request, db: Session, raw: str) -> Principal:
    """Public API: the key acts as its creator, limited to the key's scopes ∩ the creator's current rights."""
    import hashlib
    from datetime import UTC, datetime

    from app.models import ApiKey

    set_session_tenant(db, None, bypass_rls=True)
    key = db.scalar(select(ApiKey).where(ApiKey.key_hash == hashlib.sha256(raw.encode()).hexdigest()))
    now = datetime.now(UTC)
    if key is None or key.revoked_at is not None or (key.expires_at is not None and key.expires_at <= now):
        raise Unauthorized("Invalid, revoked or expired API key", code="invalid_api_key")
    user = db.get(User, key.created_by)
    tenant = db.get(Tenant, key.tenant_id)
    membership = db.scalar(select(UserTenant).where(UserTenant.tenant_id == key.tenant_id,
                                                    UserTenant.user_id == key.created_by))
    if user is None or not user.is_active or membership is None or membership.status != MembershipStatus.active:
        raise Unauthorized("The owner of this API key is no longer active", code="invalid_api_key")
    if tenant is None or tenant.status != TenantStatus.active or tenant.trial_expired:
        raise Forbidden("Tenant is not active", code="tenant_inactive")
    from app.services.license_service import module_enabled

    if not module_enabled(db, tenant.id, "api"):
        raise Forbidden("The public API is not enabled for this organisation", code="module_disabled")
    permissions = set(key.scopes) & load_permissions(db, tenant.id, user.id)
    from app.security import doc_access

    doc_access.set_scope(db, doc_access.compute(db, tenant.id, user.id))
    service_id = _resolve_service(request, db, tenant.id, user.id)
    if key.last_used_at is None or (now - key.last_used_at).total_seconds() > 60:
        key.last_used_at = now
    set_session_tenant(db, tenant.id, bypass_rls=False)
    tenant_id_var.set(str(tenant.id))
    return Principal(user=user, session_id=key.id, tenant=tenant, permissions=permissions,
                     ip=request.client.host if request.client else None,
                     user_agent=request.headers.get("user-agent"), api_key_id=key.id, service_id=service_id)



def _resolve_service(request: Request, db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID,
                     supervising: bool = False) -> uuid.UUID | None:
    """Resolve an optional explicit service scope; no header means tenant-global resources only."""
    raw = request.headers.get("x-service-id")
    if not raw:
        db.info["service_id"] = None
        return None
    try:
        service_id = uuid.UUID(raw)
    except ValueError as exc:
        raise Forbidden("Invalid service context", code="invalid_service_context") from exc
    from app.models import TenantService, TenantServiceMember

    service = db.scalar(select(TenantService).where(
        TenantService.id == service_id, TenantService.tenant_id == tenant_id, TenantService.is_active.is_(True)
    ))
    member = db.scalar(select(TenantServiceMember.id).where(
        TenantServiceMember.tenant_id == tenant_id, TenantServiceMember.service_id == service_id,
        TenantServiceMember.user_id == user_id,
    ))
    if service is None or (member is None and not supervising):
        raise Forbidden("You are not assigned to this active service", code="service_access_denied")
    db.info["service_id"] = service_id
    return service_id


def get_principal(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: Session = Depends(get_db, scope="function"),
) -> Principal:
    api_key = request.headers.get("x-api-key")
    if api_key or (credentials is not None and credentials.credentials.startswith(API_KEY_PREFIX)):
        return _api_key_principal(request, db, api_key or credentials.credentials)  # type: ignore[union-attr]
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise Unauthorized("Authentication required")
    claims = decode_access_token(credentials.credentials)

    # Identity lookups are cross-tenant by nature: use a platform-bypass context briefly.
    set_session_tenant(db, None, bypass_rls=True)
    user = db.get(User, claims.user_id)
    if user is None or not user.is_active:
        raise Unauthorized("User inactive or unknown")
    session = db.get(UserSession, claims.session_id)
    if session is None or session.revoked_at is not None or session.user_id != user.id:
        raise Unauthorized("Session revoked", code="session_revoked")

    tenant: Tenant | None = None
    permissions: set[str] = set()
    if claims.supervise:
        # Platform supervision: no membership, the Pilot sees what the tenant administrator sees and changes nothing.
        caps = PLATFORM_CAPABILITIES.get(user.platform_role.value, set()) if user.platform_role else set()
        if "platform:administer" not in caps or claims.tenant_id is None or session.tenant_id != claims.tenant_id:
            raise Forbidden("Supervision is reserved to the platform administrators", code="platform_denied")
        if request.method not in SAFE_METHODS:
            raise Forbidden("Supervision is read-only: make changes from the Pilot console", code="supervision_read_only")
        tenant = db.get(Tenant, claims.tenant_id)
        if tenant is None:
            raise Forbidden("No access to this tenant", code="tenant_access_denied")
        permissions = supervision_permissions(db, tenant.id)
    elif claims.tenant_id is not None:
        tenant = db.get(Tenant, claims.tenant_id)
        membership = db.scalar(
            select(UserTenant).where(
                UserTenant.tenant_id == claims.tenant_id, UserTenant.user_id == user.id
            )
        )
        if tenant is None or membership is None or membership.status != MembershipStatus.active:
            raise Forbidden("No access to this tenant", code="tenant_access_denied")
        if tenant.status != TenantStatus.active:
            raise Forbidden(f"Tenant is {tenant.status.value}", code="tenant_inactive")
        if tenant.trial_expired and user.platform_role is None:
            raise Forbidden("Your free demo period is over", code="demo_expired")
        permissions = load_permissions(db, tenant.id, user.id)
    from app.security import doc_access

    doc_access.set_scope(db, doc_access.compute(db, tenant.id, user.id) if tenant else None)
    service_id = _resolve_service(request, db, tenant.id, user.id, claims.supervise) if tenant else None

    # From here on, the session is strictly bound to the verified tenant (RLS enforced).
    set_session_tenant(db, tenant.id if tenant else None, bypass_rls=False)
    tenant_id_var.set(str(tenant.id) if tenant else None)

    return Principal(
        user=user,
        session_id=claims.session_id,
        tenant=tenant,
        permissions=permissions,
        ip=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
        service_id=service_id,
        supervising=claims.supervise,
    )


def require(*permissions: str) -> Callable[[Principal], Principal]:
    """Dependency factory: the principal must hold *all* the listed tenant permissions."""

    def _dep(principal: Principal = Depends(get_principal)) -> Principal:
        principal.tenant_id  # noqa: B018 — raises if no tenant
        missing = [p for p in permissions if p not in principal.permissions]
        if missing:
            raise Forbidden("Missing permission", details={"missing": missing}, code="permission_denied")
        return principal

    return _dep


def require_platform(capability: str) -> Callable[[Principal], Principal]:
    def _dep(principal: Principal = Depends(get_principal)) -> Principal:
        if capability not in principal.platform_capabilities:
            raise Forbidden("Platform privilege required", code="platform_denied")
        return principal

    return _dep
