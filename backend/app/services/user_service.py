"""Tenant membership & role administration."""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import Conflict, Forbidden, NotFound, QuotaExceeded, ValidationFailed
from app.models import MembershipStatus, Permission, Role, RolePermission, User, UserRole, UserTenant
from app.security.crypto import hash_password, validate_password_strength
from app.services import tenant_service

log = logging.getLogger(__name__)


def _roles_by_code(db: Session, tenant_id: uuid.UUID, codes: list[str]) -> list[Role]:
    roles = list(db.scalars(select(Role).where(Role.tenant_id == tenant_id, Role.code.in_(codes))))
    missing = set(codes) - {r.code for r in roles}
    if missing:
        raise ValidationFailed("Unknown roles", details={"roles": sorted(missing)}, code="unknown_role")
    return roles


def list_members(db: Session, tenant_id: uuid.UUID) -> list[tuple[UserTenant, list[Role]]]:
    memberships = db.scalars(select(UserTenant).where(UserTenant.tenant_id == tenant_id)).all()
    role_rows = db.execute(select(UserRole.user_id, Role).join(Role, Role.id == UserRole.role_id)
                           .where(UserRole.tenant_id == tenant_id)).all()
    by_user: dict[uuid.UUID, list[Role]] = {}
    for uid, role in role_rows:
        by_user.setdefault(uid, []).append(role)
    return sorted(((m, by_user.get(m.user_id, [])) for m in memberships), key=lambda x: x[0].user.full_name.lower())


def get_member(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID) -> UserTenant:
    m = db.scalar(select(UserTenant).where(UserTenant.tenant_id == tenant_id, UserTenant.user_id == user_id))
    if m is None:
        raise NotFound("User not found in this organisation")
    return m


def _set_roles(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID, codes: list[str]) -> None:
    roles = _roles_by_code(db, tenant_id, codes)
    current = {ur.role_id: ur for ur in db.scalars(select(UserRole).where(UserRole.tenant_id == tenant_id,
                                                                           UserRole.user_id == user_id))}
    wanted = {r.id for r in roles}
    for rid, ur in current.items():
        if rid not in wanted:
            db.delete(ur)
    for r in roles:
        if r.id not in current:
            db.add(UserRole(tenant_id=tenant_id, user_id=user_id, role_id=r.id))
    db.flush()


def _assert_admin_remains(db: Session, tenant_id: uuid.UUID) -> None:
    count = db.scalar(
        select(func.count()).select_from(UserRole)
        .join(Role, Role.id == UserRole.role_id)
        .join(UserTenant, (UserTenant.user_id == UserRole.user_id) & (UserTenant.tenant_id == UserRole.tenant_id))
        .where(UserRole.tenant_id == tenant_id, Role.code == "tenant_admin",
               UserTenant.status == MembershipStatus.active)
    )
    if not count:
        raise ValidationFailed("The organisation must keep at least one active Tenant Admin", code="last_admin")


def add_member(db: Session, tenant_id: uuid.UUID, *, email: str, full_name: str, password: str | None,
               department: str | None, job_title: str | None, role_codes: list[str],
               by_platform: bool = False) -> UserTenant:
    from app.services import domain_service

    if not by_platform:
        domain_service.assert_not_foreign(tenant_id, email)
    limit = tenant_service.get_quota(db, tenant_id, "users")
    if limit is not None and tenant_service.tenant_usage(db, tenant_id)["users"] >= limit:
        raise QuotaExceeded("User quota reached for this organisation", details={"limit": limit})
    _roles_by_code(db, tenant_id, role_codes)
    email = email.strip().lower()
    # Identity is global: look the user up outside tenant scope (users table has no RLS).
    user = db.scalar(select(User).where(User.email == email))
    if user is None:
        if password:
            validate_password_strength(password)
        user = User(email=email, full_name=full_name.strip(),
                    password_hash=hash_password(password) if password else None,
                    password_changed_at=datetime.now(UTC) if password else None)
        db.add(user)
        db.flush()
    elif db.scalar(select(UserTenant.id).where(UserTenant.tenant_id == tenant_id, UserTenant.user_id == user.id)):
        raise Conflict("This user is already a member of the organisation", code="already_member")
    membership = UserTenant(
        tenant_id=tenant_id, user_id=user.id, department=department, job_title=job_title,
        status=MembershipStatus.active if user.password_hash else MembershipStatus.invited,
    )
    db.add(membership)
    db.flush()
    _set_roles(db, tenant_id, user.id, role_codes)
    return membership


def update_member(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID, actor_id: uuid.UUID, *,
                  full_name: str | None, status: MembershipStatus | None, department: str | None,
                  job_title: str | None, role_codes: list[str] | None) -> UserTenant:
    m = get_member(db, tenant_id, user_id)
    if status is not None and status != m.status:
        if user_id == actor_id and status == MembershipStatus.disabled:
            raise ValidationFailed("You cannot disable your own account")
        m.status = status
    if department is not None:
        m.department = department
    if job_title is not None:
        m.job_title = job_title
    if full_name:
        m.user.full_name = full_name.strip()
    if role_codes is not None:
        _set_roles(db, tenant_id, user_id, role_codes)
    db.flush()
    _assert_admin_remains(db, tenant_id)
    return m


def belongs_elsewhere(user_id: uuid.UUID, tenant_id: uuid.UUID | None) -> bool:
    """Whether the account is also a member of another organisation. Memberships of other tenants are hidden by
    RLS inside a tenant request, so the count runs in a separate platform session (it returns a boolean only)."""
    from app.database.session import session_scope

    with session_scope(bypass_rls=True) as other:
        return bool(other.scalar(select(func.count()).select_from(UserTenant).where(
            UserTenant.user_id == user_id, UserTenant.tenant_id != tenant_id)))


def _owns_domain(tenant_id: uuid.UUID | None, email: str) -> bool:
    """The organisation verified this address's domain: its admin manages the person even across organisations."""
    from app.services import domain_service

    return tenant_id is not None and domain_service.owner_of(email) == tenant_id


def change_identity(db: Session, user: User, *, email: str | None = None, full_name: str | None = None,
                    locale: str | None = None, platform: bool = False, tenant_id: uuid.UUID | None = None,
                    actor_id: uuid.UUID | None = None) -> dict:
    """Change a person's identity (name, sign-in e-mail, language).

    The e-mail is the global sign-in identifier: a tenant admin may only change it for an account that belongs
    to their organisation alone and is not a platform account; the platform team (Pilot) may change any.
    Changing the e-mail closes the person's sessions and warns both addresses."""
    changes: dict = {}
    if full_name is not None and full_name.strip() and full_name.strip() != user.full_name:
        changes["full_name"] = {"from": user.full_name, "to": full_name.strip()}
        user.full_name = full_name.strip()
    if locale is not None and locale != user.locale:
        changes["locale"] = {"from": user.locale, "to": locale}
        user.locale = locale
    if email is not None:
        new = email.strip().lower()
        if new != user.email:
            if not platform:
                if user.platform_role is not None:
                    raise Forbidden("This is a platform account: only the platform team can change its e-mail",
                                    code="platform_account")
                from app.services import domain_service

                if tenant_id is not None:
                    domain_service.assert_not_foreign(tenant_id, new)
                if belongs_elsewhere(user.id, tenant_id) and not _owns_domain(tenant_id, user.email):
                    raise ValidationFailed("This account belongs to several organisations: ask the platform support "
                                           "to change its e-mail", code="multi_tenant_account")
            if db.scalar(select(User.id).where(func.lower(User.email) == new, User.id != user.id)):
                raise Conflict("Another account already uses this e-mail address", code="email_taken")
            old = user.email
            user.email = new
            changes["email"] = {"from": old, "to": new}
            from app.services import access_service
            from app.services.notification_service import send_email

            if user.id != actor_id:
                access_service.revoke_sessions(db, user.id)
            text = (f"Bonjour {user.full_name},\n\nL'adresse de connexion de votre compte Doctasens AI a été modifiée "
                    f"par un administrateur : {old} → {new}.\nSi vous n'êtes pas à l'origine de cette demande, "
                    "contactez votre administrateur.")
            for addr in (old, new):
                try:
                    send_email(addr, "Votre adresse de connexion Doctasens AI a changé", text, tenant_id=tenant_id)
                except Exception:  # noqa: BLE001 - mail is best effort, the change itself is audited
                    log.warning("email_change_notice_failed", extra={"to_domain": addr.split("@")[-1]})
    db.flush()
    return changes


def set_member_password(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID, password: str) -> UserTenant:
    m = get_member(db, tenant_id, user_id)
    validate_password_strength(password)
    # A tenant admin may only set a password for accounts that belong exclusively to their tenant.
    if belongs_elsewhere(user_id, tenant_id) and not _owns_domain(tenant_id, m.user.email):
        raise ValidationFailed("This account belongs to several organisations; the user must reset it himself")
    m.user.password_hash = hash_password(password)
    m.user.password_changed_at = datetime.now(UTC)
    if m.status == MembershipStatus.invited:
        m.status = MembershipStatus.active
    db.flush()
    return m


def remove_member(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID, actor_id: uuid.UUID) -> None:
    if user_id == actor_id:
        raise ValidationFailed("You cannot remove yourself")
    m = get_member(db, tenant_id, user_id)
    for ur in db.scalars(select(UserRole).where(UserRole.tenant_id == tenant_id, UserRole.user_id == user_id)):
        db.delete(ur)
    db.delete(m)
    db.flush()
    _assert_admin_remains(db, tenant_id)


# ------------------------------------------------------------------ roles
def upsert_role(db: Session, tenant_id: uuid.UUID, *, role_id: uuid.UUID | None, code: str, name: str,
                description: str | None, permissions: list[str]) -> Role:
    valid = set(db.scalars(select(Permission.code)))
    unknown = set(permissions) - valid
    if unknown:
        raise ValidationFailed("Unknown permissions", details={"permissions": sorted(unknown)})
    if role_id:
        role = db.scalar(select(Role).where(Role.id == role_id, Role.tenant_id == tenant_id))
        if role is None:
            raise NotFound("Role not found")
        if role.is_system and role.code == "tenant_admin":
            raise ValidationFailed("The Tenant Admin role cannot be modified")
    else:
        if db.scalar(select(Role.id).where(Role.tenant_id == tenant_id, Role.code == code)):
            raise Conflict("A role with this code already exists")
        role = Role(tenant_id=tenant_id, code=code, is_system=False, name=name)
        db.add(role)
        db.flush()
    role.name = name
    role.description = description
    role.permissions[:] = [p for p in role.permissions if p.permission_code in permissions]
    have = {p.permission_code for p in role.permissions}
    for perm in permissions:
        if perm not in have:
            role.permissions.append(RolePermission(tenant_id=tenant_id, permission_code=perm))
    db.flush()
    return role


def delete_role(db: Session, tenant_id: uuid.UUID, role_id: uuid.UUID) -> None:
    role = db.scalar(select(Role).where(Role.id == role_id, Role.tenant_id == tenant_id))
    if role is None:
        raise NotFound("Role not found")
    if role.is_system:
        raise ValidationFailed("System roles cannot be deleted")
    if db.scalar(select(func.count()).select_from(UserRole).where(UserRole.role_id == role_id)):
        raise Conflict("Role is still assigned to users")
    db.delete(role)
    db.flush()
