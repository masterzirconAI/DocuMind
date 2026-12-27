"""Pilot (platform Super Admin): packs, licences, modules/connectors per tenant, user access, connectors for tenants."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import Conflict, NotFound, ValidationFailed
from app.database.session import get_db, set_session_tenant
from app.models import (
    Connector,
    LicenseGrant,
    MembershipStatus,
    Role,
    SubscriptionPlan,
    Tenant,
    User,
    UserRole,
    UserSession,
    UserTenant,
)
from app.security.context import Principal, require_platform
from app.services import access_service, connector_service, license_service

router = APIRouter(prefix="/platform", tags=["Pilot"])
READ, ADMIN = require_platform("platform:read"), require_platform("platform:administer")


def _db(db: Session) -> Session:
    set_session_tenant(db, None, bypass_rls=True)
    return db


def _tenant(db: Session, tenant_id: uuid.UUID) -> Tenant:
    t = db.get(Tenant, tenant_id)
    if t is None:
        raise NotFound("Tenant not found")
    return t


# ------------------------------------------------------------------ packs
class PlanIn(BaseModel):
    code: str = Field(pattern=r"^[a-z][a-z0-9_-]{1,49}$")
    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    max_users: int = Field(ge=1, le=1_000_000)
    max_storage_gb: int = Field(ge=1, le=1_000_000)
    monthly_ai_credits: int = Field(ge=0, le=100_000_000)
    modules: list[str] = Field(default_factory=list)
    is_active: bool = True


def _plan_out(p: SubscriptionPlan) -> dict[str, Any]:
    return {"id": str(p.id), "code": p.code, "name": p.name, "description": p.description, "max_users": p.max_users,
            "max_storage_bytes": p.max_storage_bytes, "monthly_ai_credits": p.monthly_ai_credits, "modules": p.modules,
            "is_active": p.is_active}


def _check_modules(mods: list[str]) -> list[str]:
    bad = [m for m in mods if m not in license_service.MODULES]
    if bad:
        raise ValidationFailed("Unknown modules", details={"modules": bad}, code="unknown_module")
    return sorted(set(mods))


@router.get("/modules")
def module_catalogue(_: Principal = Depends(READ)) -> dict[str, Any]:
    return {"modules": license_service.MODULES, "metrics": license_service.METRICS}


@router.post("/plans", status_code=201)
def create_plan(body: PlanIn, p: Principal = Depends(ADMIN), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    _db(db)
    if db.scalar(select(SubscriptionPlan.id).where(SubscriptionPlan.code == body.code)):
        raise Conflict("A pack with this code already exists", code="plan_exists")
    plan = SubscriptionPlan(code=body.code, name=body.name, description=body.description, max_users=body.max_users,
                            max_storage_bytes=body.max_storage_gb * 1024**3, monthly_ai_credits=body.monthly_ai_credits,
                            modules=_check_modules(body.modules), is_active=body.is_active)
    db.add(plan)
    db.flush()
    p.audit(db, "platform.plan_created", tenant_id=None, resource_type="plan", resource_id=plan.id, details={"code": plan.code})
    return _plan_out(plan)


@router.put("/plans/{plan_id}")
def update_plan(plan_id: uuid.UUID, body: PlanIn, p: Principal = Depends(ADMIN), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    _db(db)
    plan = db.get(SubscriptionPlan, plan_id)
    if plan is None:
        raise NotFound("Pack not found")
    plan.name, plan.description, plan.max_users = body.name, body.description, body.max_users
    plan.max_storage_bytes, plan.monthly_ai_credits = body.max_storage_gb * 1024**3, body.monthly_ai_credits
    plan.modules, plan.is_active = _check_modules(body.modules), body.is_active
    db.flush()
    for t in db.scalars(select(Tenant).where(Tenant.plan_id == plan.id)):  # quotas follow the pack
        license_service.recompute_quotas(db, t)
    p.audit(db, "platform.plan_updated", tenant_id=None, resource_type="plan", resource_id=plan.id)
    return _plan_out(plan)


# ------------------------------------------------------------------ licences
class PlanChange(BaseModel):
    plan_code: str
    reset_modules: bool = True


class GrantIn(BaseModel):
    metric: str
    quantity: int = Field(ge=1)
    reason: str | None = Field(default=None, max_length=500)
    expires_at: datetime | None = None


@router.get("/tenants/{tenant_id}/licenses")
def licences(tenant_id: uuid.UUID, _: Principal = Depends(READ), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    _db(db)
    return license_service.licence_view(db, _tenant(db, tenant_id))


@router.put("/tenants/{tenant_id}/plan")
def change_plan(tenant_id: uuid.UUID, body: PlanChange, p: Principal = Depends(ADMIN), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    _db(db)
    t = _tenant(db, tenant_id)
    plan = db.scalar(select(SubscriptionPlan).where(SubscriptionPlan.code == body.plan_code, SubscriptionPlan.is_active))
    if plan is None:
        raise NotFound(f"Unknown pack '{body.plan_code}'")
    old = t.plan.code if t.plan else None
    license_service.change_plan(db, t, plan, reset_modules=body.reset_modules)
    p.audit(db, "platform.tenant_plan_changed", tenant_id=None, resource_type="tenant", resource_id=t.id,
            details={"from": old, "to": plan.code})
    return license_service.licence_view(db, t)


@router.post("/tenants/{tenant_id}/licenses", status_code=201)
def grant_licence(tenant_id: uuid.UUID, body: GrantIn, p: Principal = Depends(ADMIN), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    _db(db)
    t = _tenant(db, tenant_id)
    g = license_service.grant(db, t, metric=body.metric, quantity=body.quantity, reason=body.reason,
                              expires_at=body.expires_at, granted_by=p.user.id)
    p.audit(db, "platform.licence_granted", tenant_id=None, resource_type="tenant", resource_id=t.id,
            details={"metric": g.metric, "quantity": g.quantity, "expires_at": body.expires_at.isoformat() if body.expires_at else None})
    return license_service.licence_view(db, t)


@router.post("/tenants/{tenant_id}/licenses/{grant_id}/revoke")
def revoke_licence(tenant_id: uuid.UUID, grant_id: uuid.UUID, p: Principal = Depends(ADMIN),
                   db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    from datetime import UTC

    _db(db)
    t = _tenant(db, tenant_id)
    g = db.get(LicenseGrant, grant_id)
    if g is None or g.tenant_id != t.id:
        raise NotFound("Licence grant not found")
    if g.revoked_at is None:
        g.revoked_at = datetime.now(UTC)
        db.flush()
        license_service.recompute_quotas(db, t)
        p.audit(db, "platform.licence_revoked", tenant_id=None, resource_type="tenant", resource_id=t.id,
                details={"metric": g.metric, "quantity": g.quantity})
    return license_service.licence_view(db, t)


# ------------------------------------------------------------------ modules
class ModulesIn(BaseModel):
    modules: dict[str, bool]


@router.get("/tenants/{tenant_id}/modules")
def tenant_modules(tenant_id: uuid.UUID, _: Principal = Depends(READ), db: Session = Depends(get_db, scope="function")) -> dict[str, bool]:
    _db(db)
    return license_service.enabled_modules(db, _tenant(db, tenant_id).id)


@router.put("/tenants/{tenant_id}/modules")
def set_tenant_modules(tenant_id: uuid.UUID, body: ModulesIn, p: Principal = Depends(ADMIN),
                       db: Session = Depends(get_db, scope="function")) -> dict[str, bool]:
    _db(db)
    t = _tenant(db, tenant_id)
    out = license_service.set_modules(db, t.id, body.modules)
    p.audit(db, "platform.tenant_modules_changed", tenant_id=None, resource_type="tenant", resource_id=t.id,
            details={"changes": body.modules})
    return out


# ------------------------------------------------------------------ tenant supervision
SUPERVISION_MINUTES = 60


@router.post("/tenants/{tenant_id}/supervise")
def supervise_tenant(tenant_id: uuid.UUID, p: Principal = Depends(ADMIN),
                     db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    """Open a read-only view of a tenant as its administrator sees it (60 min, no refresh, audited in the tenant)."""
    from datetime import timedelta

    from app.core.config import get_settings
    from app.schemas.identity import TenantBrief, UserOut
    from app.security.context import supervision_permissions
    from app.security.crypto import create_access_token, new_refresh_token

    _db(db)
    t = _tenant(db, tenant_id)
    expires = datetime.now(UTC) + timedelta(minutes=SUPERVISION_MINUTES)
    _, token_hash = new_refresh_token()  # never handed out: this session cannot be refreshed
    session = UserSession(user_id=p.user.id, tenant_id=t.id, token_hash=token_hash, expires_at=expires,
                          ip_address=p.ip, user_agent=(p.user_agent or "")[:400] or None)
    db.add(session)
    db.flush()
    p.audit(db, "platform.supervision_started", tenant_id=t.id, resource_type="tenant", resource_id=t.id,
            details={"read_only": True, "minutes": SUPERVISION_MINUTES})
    return {
        "access_token": create_access_token(p.user.id, t.id, session.id, supervise=True, ttl_minutes=SUPERVISION_MINUTES),
        "token_type": "bearer", "expires_in": SUPERVISION_MINUTES * 60,
        "user": UserOut.model_validate(p.user).model_dump(mode="json"),
        "tenant": TenantBrief.model_validate(t).model_dump(mode="json"), "tenants": [],
        "permissions": sorted(supervision_permissions(db, t.id)), "platform_capabilities": [],
        "supervision": {"tenant_id": str(t.id), "tenant_name": t.name, "expires_at": expires.isoformat(),
                        "read_only": True, "session_id": str(session.id)},
        "public_app_url": get_settings().public_app_url,
    }


@router.post("/supervision/{session_id}/end")
def end_supervision(session_id: uuid.UUID, p: Principal = Depends(ADMIN), db: Session = Depends(get_db, scope="function")) -> dict[str, bool]:
    _db(db)
    s = db.get(UserSession, session_id)
    if s is None or s.user_id != p.user.id:
        raise NotFound("Supervision session not found")
    if s.revoked_at is None:
        s.revoked_at = datetime.now(UTC)
        p.audit(db, "platform.supervision_ended", tenant_id=s.tenant_id, resource_type="tenant", resource_id=s.tenant_id)
    return {"ended": True}


# ------------------------------------------------------------------ user access
class AccessChange(BaseModel):
    status: MembershipStatus


class ResetIn(BaseModel):
    password: str | None = Field(default=None, max_length=200, description="Leave empty to generate a temporary password")


@router.get("/tenants/{tenant_id}/users")
def tenant_users(tenant_id: uuid.UUID, _: Principal = Depends(READ), db: Session = Depends(get_db, scope="function")) -> list[dict[str, Any]]:
    _db(db)
    t = _tenant(db, tenant_id)
    members = db.scalars(select(UserTenant).where(UserTenant.tenant_id == t.id)).all()
    roles: dict[uuid.UUID, list[str]] = {}
    admins: set[uuid.UUID] = set()
    for ur, r in db.execute(select(UserRole, Role).join(Role, Role.id == UserRole.role_id).where(UserRole.tenant_id == t.id)):
        roles.setdefault(ur.user_id, []).append(r.name)
        if r.code == "tenant_admin":
            admins.add(ur.user_id)
    return [{"id": str(m.user.id), "email": m.user.email, "full_name": m.user.full_name, "status": m.status.value,
             "is_tenant_admin": m.user_id in admins,
             "department": m.department, "job_title": m.job_title, "locale": m.user.locale,
             "is_active": m.user.is_active, "roles": roles.get(m.user_id, []), "last_login_at": m.user.last_login_at,
             "must_change_password": m.user.must_change_password} for m in members]


def _member(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID) -> UserTenant:
    m = db.scalar(select(UserTenant).where(UserTenant.tenant_id == tenant_id, UserTenant.user_id == user_id))
    if m is None:
        raise NotFound("User is not a member of this tenant")
    return m


class TenantAdminIn(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=1, max_length=200)
    department: str | None = Field(default=None, max_length=120)
    job_title: str | None = Field(default=None, max_length=120)
    # Optional temporary password (changed at first sign-in); without it an invitation link is sent / shown.
    temporary_password: str | None = Field(default=None, min_length=1, max_length=200)


ADMIN_ROLE = "tenant_admin"


def _role_codes(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID) -> list[str]:
    return list(db.scalars(select(Role.code).join(UserRole, UserRole.role_id == Role.id)
                           .where(UserRole.tenant_id == tenant_id, UserRole.user_id == user_id)))


@router.post("/tenants/{tenant_id}/admins", status_code=201)
def add_tenant_admin(tenant_id: uuid.UUID, body: TenantAdminIn, p: Principal = Depends(ADMIN),
                     db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    """Create an administrator for an organisation, or promote an existing member. A new account receives an
    invitation link (e-mailed when SMTP is configured, otherwise returned here), or a temporary password that must
    be changed at first sign-in."""
    from app.security.crypto import hash_password, validate_password_strength
    from app.services import token_service, user_service

    _db(db)
    t = _tenant(db, tenant_id)
    email = str(body.email).lower()
    existing = db.scalar(select(User).where(User.email == email))
    member = existing and db.scalar(select(UserTenant).where(UserTenant.tenant_id == t.id,
                                                             UserTenant.user_id == existing.id))
    invitation: dict[str, Any] = {}
    if member:
        codes = _role_codes(db, t.id, existing.id)
        if ADMIN_ROLE in codes:
            raise Conflict("This person is already an administrator of the organisation", code="already_admin")
        user_service.update_member(db, t.id, existing.id, p.user.id, full_name=None, status=None, department=None,
                                   job_title=None, role_codes=[*codes, ADMIN_ROLE])
        user, created = existing, False
    else:
        if body.temporary_password and existing is None:
            validate_password_strength(body.temporary_password)
        m = user_service.add_member(db, t.id, email=email, full_name=body.full_name, password=None,
                                    department=body.department, job_title=body.job_title, role_codes=[ADMIN_ROLE], by_platform=True)
        user, created = m.user, existing is None
        if created and body.temporary_password:
            user.password_hash = hash_password(body.temporary_password)
            user.password_changed_at = datetime.now(UTC)
            user.must_change_password = True
            m.status = MembershipStatus.active
        elif not user.password_hash:
            invitation = token_service.send_invitation(db, user, t.id, p.user.full_name)
    db.flush()
    p.audit(db, "platform.tenant_admin_added", tenant_id=t.id, resource_type="user", resource_id=user.id,
            details={"email": user.email, "promoted": bool(member), "created": created,
                     "invitation": invitation.get("invitation_status"),
                     "temporary_password": bool(created and body.temporary_password)})
    return {"id": str(user.id), "email": user.email, "full_name": user.full_name, "promoted": bool(member),
            "created": created, "must_change_password": user.must_change_password, **invitation}


@router.get("/tenants/{tenant_id}/roles")
def tenant_roles(tenant_id: uuid.UUID, _: Principal = Depends(READ), db: Session = Depends(get_db, scope="function")) -> list[dict[str, Any]]:
    _db(db)
    t = _tenant(db, tenant_id)
    rows = db.scalars(select(Role).where(Role.tenant_id == t.id).order_by(Role.is_system.desc(), Role.name))
    return [{"code": r.code, "name": r.name, "is_system": r.is_system} for r in rows]


class BulkUserRow(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=1, max_length=200)
    role_code: str = Field(default="standard_user", max_length=60)
    department: str | None = Field(default=None, max_length=120)
    job_title: str | None = Field(default=None, max_length=120)


class BulkUsersIn(BaseModel):
    users: list[BulkUserRow] = Field(min_length=1, max_length=200)
    # Optional temporary password for the new accounts (changed at first sign-in); otherwise invitation links.
    temporary_password: str | None = Field(default=None, min_length=1, max_length=200)


@router.post("/tenants/{tenant_id}/users/bulk")
def bulk_create_users(tenant_id: uuid.UUID, body: BulkUsersIn, p: Principal = Depends(ADMIN),
                      db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    """Create several users of an organisation at once, each with a role. Every row is independent: a duplicate or
    an unknown role is reported for that row and does not cancel the others. Quotas still apply."""
    from app.core.errors import DomainError
    from app.security.crypto import hash_password, validate_password_strength
    from app.services import token_service, user_service

    _db(db)
    t = _tenant(db, tenant_id)
    if body.temporary_password:
        validate_password_strength(body.temporary_password)
    temp_hash = hash_password(body.temporary_password) if body.temporary_password else None
    results: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in body.users:
        email = str(row.email).lower()
        if email in seen:
            results.append({"email": email, "status": "error", "error": "Adresse en double dans la liste"})
            continue
        seen.add(email)
        try:
            with db.begin_nested():
                m = user_service.add_member(db, t.id, email=email, full_name=row.full_name, password=None,
                                            department=row.department, job_title=row.job_title,
                                            role_codes=[row.role_code], by_platform=True)
                out: dict[str, Any] = {"email": email, "id": str(m.user_id), "full_name": m.user.full_name,
                                       "role_code": row.role_code, "status": "created"}
                if m.user.password_hash:
                    out["status"] = "added"  # existing account (another organisation): keeps its own password
                elif temp_hash:
                    m.user.password_hash, m.user.must_change_password = temp_hash, True
                    m.user.password_changed_at = datetime.now(UTC)
                    m.status = MembershipStatus.active
                    out["temporary_password"] = True
                else:
                    out.update(token_service.send_invitation(db, m.user, t.id, p.user.full_name))
            results.append(out)
        except DomainError as exc:
            results.append({"email": email, "status": "error", "error": exc.message, "code": exc.code})
    created = [r for r in results if r["status"] != "error"]
    p.audit(db, "platform.users_bulk_created", tenant_id=t.id, resource_type="tenant", resource_id=t.id,
            details={"created": len(created), "errors": len(results) - len(created),
                     "emails": [r["email"] for r in created][:200], "temporary_password": bool(temp_hash)})
    return {"created": len(created), "errors": len(results) - len(created), "results": results}


@router.delete("/tenants/{tenant_id}/admins/{user_id}")
def remove_tenant_admin(tenant_id: uuid.UUID, user_id: uuid.UUID, p: Principal = Depends(ADMIN),
                        db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    """Withdraw the administrator role (the person stays a member). The last administrator cannot be removed."""
    from app.services import user_service

    _db(db)
    t = _tenant(db, tenant_id)
    _member(db, t.id, user_id)
    codes = _role_codes(db, t.id, user_id)
    if ADMIN_ROLE not in codes:
        raise NotFound("This person is not an administrator of the organisation")
    remaining = [c for c in codes if c != ADMIN_ROLE] or ["standard_user"]
    user_service.update_member(db, t.id, user_id, p.user.id, full_name=None, status=None, department=None,
                               job_title=None, role_codes=remaining)
    p.audit(db, "platform.tenant_admin_removed", tenant_id=t.id, resource_type="user", resource_id=user_id,
            details={"roles": remaining})
    return {"id": str(user_id), "roles": remaining}


# ------------------------------------------------------------------ sectors & socles
class SectorIn(BaseModel):
    service_code: str = Field(min_length=2, max_length=60)
    service_name: str = Field(min_length=1, max_length=160)
    socles: list[str] = Field(min_length=1, max_length=20)


@router.get("/socles")
def socle_catalog(_: Principal = Depends(READ)) -> list[dict[str, Any]]:
    from app.services import sector_service

    return sector_service.catalog()


@router.get("/tenants/{tenant_id}/sectors")
def tenant_sectors(tenant_id: uuid.UUID, _: Principal = Depends(READ), db: Session = Depends(get_db, scope="function")) -> list[dict[str, Any]]:
    from app.services import sector_service

    _db(db)
    return sector_service.overview(db, _tenant(db, tenant_id).id)


@router.post("/tenants/{tenant_id}/sectors")
def activate_sector(tenant_id: uuid.UUID, body: SectorIn, p: Principal = Depends(ADMIN),
                    db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    """Create (or reuse) the service of a business sector and load its default socle plus additional socles."""
    from app.services import sector_service

    _db(db)
    t = _tenant(db, tenant_id)
    result = sector_service.activate(db, t.id, service_code=body.service_code, service_name=body.service_name,
                                     socles=body.socles, actor_id=p.user.id)
    p.audit(db, "platform.sector_activated", tenant_id=t.id, resource_type="service",
            resource_id=uuid.UUID(result["service"]["id"]),
            details={"service": result["service"]["code"], "socles": [s["socle"] + ":" + s["status"] for s in result["steps"]]})
    return result


class PilotUserUpdate(BaseModel):
    email: EmailStr | None = None
    full_name: str | None = Field(default=None, max_length=200)
    locale: Literal["fr", "en"] | None = None
    department: str | None = Field(default=None, max_length=120)
    job_title: str | None = Field(default=None, max_length=120)


@router.patch("/tenants/{tenant_id}/users/{user_id}")
def pilot_update_user(tenant_id: uuid.UUID, user_id: uuid.UUID, body: PilotUserUpdate, p: Principal = Depends(ADMIN),
                      db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    """The platform team may correct anyone's identity, including the sign-in e-mail of a multi-organisation account."""
    from app.services import user_service

    _db(db)
    m = _member(db, _tenant(db, tenant_id).id, user_id)
    changes = user_service.change_identity(db, m.user, email=body.email, full_name=body.full_name, locale=body.locale,
                                           platform=True, actor_id=p.user.id)
    for field in ("department", "job_title"):
        value = getattr(body, field)
        if value is not None and value != getattr(m, field):
            changes[field] = {"from": getattr(m, field), "to": value or None}
            setattr(m, field, value or None)
    p.audit(db, "platform.user_updated", tenant_id=tenant_id, resource_type="user", resource_id=user_id, details=changes)
    return {"id": str(user_id), "email": m.user.email, "full_name": m.user.full_name, "locale": m.user.locale,
            "department": m.department, "job_title": m.job_title, "changed": sorted(changes)}


@router.put("/tenants/{tenant_id}/users/{user_id}/access")
def set_access(tenant_id: uuid.UUID, user_id: uuid.UUID, body: AccessChange, p: Principal = Depends(ADMIN),
               db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    _db(db)
    m = _member(db, _tenant(db, tenant_id).id, user_id)
    m.status = body.status
    if body.status == MembershipStatus.disabled:
        access_service.revoke_sessions(db, user_id)
    p.audit(db, "platform.user_access_changed", tenant_id=tenant_id, resource_type="user", resource_id=user_id,
            details={"status": body.status.value})
    return {"id": str(user_id), "status": m.status.value}


@router.post("/tenants/{tenant_id}/users/{user_id}/reset-password")
def pilot_reset_password(tenant_id: uuid.UUID, user_id: uuid.UUID, body: ResetIn, p: Principal = Depends(ADMIN),
                         db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    _db(db)
    m = _member(db, _tenant(db, tenant_id).id, user_id)
    password = access_service.reset_password(db, m.user, new_password=body.password or None)
    p.audit(db, "platform.user_password_reset", tenant_id=tenant_id, resource_type="user", resource_id=user_id)
    return {"temporary_password": None if body.password else password, "must_change_password": True}


@router.post("/tenants/{tenant_id}/users/{user_id}/revoke-sessions")
def pilot_revoke_sessions(tenant_id: uuid.UUID, user_id: uuid.UUID, p: Principal = Depends(ADMIN),
                          db: Session = Depends(get_db, scope="function")) -> dict[str, int]:
    _db(db)
    _member(db, _tenant(db, tenant_id).id, user_id)
    n = access_service.revoke_sessions(db, user_id)
    p.audit(db, "platform.user_sessions_revoked", tenant_id=tenant_id, resource_type="user", resource_id=user_id)
    return {"revoked": n}


@router.post("/tenants/{tenant_id}/users/{user_id}/reset-devices")
def pilot_reset_devices(tenant_id: uuid.UUID, user_id: uuid.UUID, p: Principal = Depends(ADMIN),
                        db: Session = Depends(get_db, scope="function")) -> dict[str, int]:
    """Lost phone: forget the phones that approve this person's sign-ins."""
    from app.services import user_admin_service

    _db(db)
    _, n = user_admin_service.reset_phones(db, _tenant(db, tenant_id).id, user_id)
    p.audit(db, "platform.user_devices_reset", tenant_id=tenant_id, resource_type="user", resource_id=user_id, details={"count": n})
    return {"removed": n}


# ------------------------------------------------------------------ connectors for tenants
class PilotConnectorIn(BaseModel):
    tenant_ids: list[uuid.UUID] = Field(default_factory=list)
    all_tenants: bool = False
    name: str = Field(min_length=1, max_length=120)
    kind: str
    config: dict[str, Any] = Field(default_factory=dict)
    secrets: dict[str, str] = Field(default_factory=dict)
    tags: list[str] = Field(default_factory=list, max_length=10)
    poll_minutes: int = Field(default=15, ge=5, le=1440)
    is_active: bool = True
    enable_module: bool = True


def _tenant_owner(db: Session, tenant_id: uuid.UUID) -> uuid.UUID:
    """Imported documents are attributed to the tenant's administrator (a member of the tenant)."""
    owner = db.scalar(select(UserRole.user_id).join(Role, Role.id == UserRole.role_id)
                      .join(UserTenant, (UserTenant.user_id == UserRole.user_id) & (UserTenant.tenant_id == UserRole.tenant_id))
                      .where(UserRole.tenant_id == tenant_id, Role.code == "tenant_admin",
                             UserTenant.status == MembershipStatus.active).limit(1))
    if owner is None:
        raise ValidationFailed("This tenant has no active administrator", code="no_tenant_admin")
    return owner


@router.post("/connectors", status_code=201)
def pilot_create_connectors(body: PilotConnectorIn, p: Principal = Depends(ADMIN), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    """Configure one connector for one tenant, a list of tenants, or every active tenant."""
    _db(db)
    if body.all_tenants:
        tenants = list(db.scalars(select(Tenant).where(Tenant.status == "active")))
    else:
        tenants = [_tenant(db, tid) for tid in dict.fromkeys(body.tenant_ids)]
    if not tenants:
        raise ValidationFailed("Choose at least one tenant", code="no_tenant")
    created = []
    for t in tenants:
        config, secret_values = connector_service.validate(db, t.id, body.kind, body.config, body.secrets, None, None)
        if body.enable_module:
            license_service.set_modules(db, t.id, {f"connector.{body.kind}": True})
        c = Connector(tenant_id=t.id, created_by=_tenant_owner(db, t.id), name=body.name.strip(), kind=body.kind,
                      config=config, secrets_encrypted=connector_service.seal(secret_values),
                      tags=[x.strip().lower()[:80] for x in body.tags if x.strip()], poll_minutes=body.poll_minutes,
                      is_active=body.is_active)
        db.add(c)
        db.flush()
        created.append({"tenant_id": str(t.id), "tenant": t.name, "connector_id": str(c.id)})
    p.audit(db, "platform.connectors_created", tenant_id=None, resource_type="connector",
            details={"kind": body.kind, "name": body.name, "tenants": [c["tenant_id"] for c in created]})
    return {"created": created}


@router.get("/tenants/{tenant_id}/connectors")
def pilot_tenant_connectors(tenant_id: uuid.UUID, _: Principal = Depends(READ), db: Session = Depends(get_db, scope="function")) -> list[dict[str, Any]]:
    _db(db)
    t = _tenant(db, tenant_id)
    return [connector_service.connector_out(c) for c in db.scalars(select(Connector).where(Connector.tenant_id == t.id))]


@router.delete("/tenants/{tenant_id}/connectors/{connector_id}")
def pilot_delete_connector(tenant_id: uuid.UUID, connector_id: uuid.UUID, p: Principal = Depends(ADMIN),
                           db: Session = Depends(get_db, scope="function")) -> dict[str, str]:
    _db(db)
    c = db.get(Connector, connector_id)
    if c is None or c.tenant_id != tenant_id:
        raise NotFound("Connector not found")
    db.delete(c)
    p.audit(db, "platform.connector_deleted", tenant_id=tenant_id, resource_type="connector", resource_id=connector_id)
    return {"message": "Connector deleted"}


@router.post("/tenants/{tenant_id}/connectors/{connector_id}/run")
def pilot_run_connector(tenant_id: uuid.UUID, connector_id: uuid.UUID, p: Principal = Depends(ADMIN),
                        db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    _db(db)
    c = db.get(Connector, connector_id)
    if c is None or c.tenant_id != tenant_id:
        raise NotFound("Connector not found")
    db.commit()
    return connector_service.run(tenant_id, connector_id)



# ------------------------------------------------------------------ platform team (Pilot, support, auditors)
STAFF_ROLES = {"super_admin": "Pilote (super admin)", "support_admin": "Support", "auditor": "Auditeur"}


class StaffIn(BaseModel):
    email: str = Field(min_length=3, max_length=320, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    full_name: str = Field(min_length=1, max_length=200)
    platform_role: str


class StaffRoleIn(BaseModel):
    platform_role: str


def _staff_out(u: Any) -> dict[str, Any]:
    return {"id": str(u.id), "email": u.email, "full_name": u.full_name, "platform_role": u.platform_role.value,
            "is_active": u.is_active, "has_password": bool(u.password_hash), "last_login_at": u.last_login_at}


def _check_role(role: str) -> Any:
    from app.models import PlatformRole

    if role not in STAFF_ROLES:
        raise ValidationFailed("Unknown platform role", code="unknown_role")
    return PlatformRole(role)


def _keep_a_pilot(db: Session, leaving: uuid.UUID) -> None:
    from sqlalchemy import func

    from app.models import PlatformRole, User

    n = db.scalar(select(func.count()).select_from(User).where(User.platform_role == PlatformRole.super_admin,
                                                                User.is_active.is_(True), User.id != leaving))
    if not n:
        raise ValidationFailed("The platform must keep at least one active super admin", code="last_super_admin")


@router.get("/staff")
def list_staff(_: Principal = Depends(READ), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    from app.models import User

    _db(db)
    rows = db.scalars(select(User).where(User.platform_role.is_not(None)).order_by(User.full_name))
    return {"roles": STAFF_ROLES, "members": [_staff_out(u) for u in rows]}


@router.post("/staff", status_code=201)
def add_staff(body: StaffIn, p: Principal = Depends(ADMIN), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    from app.models import User
    from app.services import token_service

    _db(db)
    role = _check_role(body.platform_role)
    email = body.email.strip().lower()
    user = db.scalar(select(User).where(User.email == email))
    if user is None:
        user = User(email=email, full_name=body.full_name.strip())
        db.add(user)
        db.flush()
    elif user.platform_role is not None:
        raise Conflict("This person is already in the platform team", code="already_staff")
    user.platform_role = role
    invitation = token_service.send_invitation(db, user, None, p.user.full_name) if not user.password_hash else {}
    p.audit(db, "platform.staff_added", tenant_id=None, resource_type="user", resource_id=user.id,
            details={"email": email, "role": role.value})
    return {**_staff_out(user), **invitation}


@router.put("/staff/{user_id}")
def set_staff_role(user_id: uuid.UUID, body: StaffRoleIn, p: Principal = Depends(ADMIN), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    from app.models import PlatformRole, User

    _db(db)
    user = db.get(User, user_id)
    if user is None or user.platform_role is None:
        raise NotFound("Platform member not found")
    role = _check_role(body.platform_role)
    if user.platform_role == PlatformRole.super_admin and role != PlatformRole.super_admin:
        _keep_a_pilot(db, user.id)
    user.platform_role = role
    access_service.revoke_sessions(db, user.id)  # new capabilities at next sign-in
    p.audit(db, "platform.staff_role_changed", tenant_id=None, resource_type="user", resource_id=user.id,
            details={"role": role.value})
    return _staff_out(user)


@router.delete("/staff/{user_id}")
def remove_staff(user_id: uuid.UUID, p: Principal = Depends(ADMIN), db: Session = Depends(get_db, scope="function")) -> dict[str, str]:
    from app.models import PlatformRole, User

    _db(db)
    user = db.get(User, user_id)
    if user is None or user.platform_role is None:
        raise NotFound("Platform member not found")
    if user.id == p.user.id:
        raise ValidationFailed("You cannot remove yourself from the platform team")
    if user.platform_role == PlatformRole.super_admin:
        _keep_a_pilot(db, user.id)
    user.platform_role = None
    access_service.revoke_sessions(db, user.id)
    p.audit(db, "platform.staff_removed", tenant_id=None, resource_type="user", resource_id=user.id)
    return {"message": "Removed from the platform team"}
