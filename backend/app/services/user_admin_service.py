"""Tenant administrator's user tools: sessions, account unlock, per-user module licences.

Sessions are shown and closed only for this organisation (``user_sessions.tenant_id``); a person who also works for
another organisation keeps those sessions. Module licences apply to modules sold "per user": the seats bought
(approved licence requests still running) bound how many people can hold one."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.errors import Conflict, NotFound, ValidationFailed
from app.core.rate_limit import clear
from app.models import (
    BillingEntry,
    LicenceRequest,
    MobileDevice,
    ModulePrice,
    User,
    UserModuleLicence,
    UserSession,
    UserTenant,
)
from app.services.license_service import MODULES, enabled_modules


def _member(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID) -> User:
    if db.scalar(select(UserTenant.id).where(UserTenant.tenant_id == tenant_id, UserTenant.user_id == user_id)) is None:
        raise NotFound("Member not found")
    user = db.get(User, user_id)
    assert user is not None
    return user


# ------------------------------------------------------------------ sessions
def sessions(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID) -> list[dict]:
    _member(db, tenant_id, user_id)
    now = datetime.now(UTC)
    rows = db.scalars(select(UserSession).where(UserSession.user_id == user_id, UserSession.tenant_id == tenant_id,
                                                UserSession.revoked_at.is_(None), UserSession.expires_at > now)
                      .order_by(UserSession.created_at.desc())).all()
    return [{"id": s.id, "created_at": s.created_at, "expires_at": s.expires_at, "ip_address": s.ip_address,
             "user_agent": getattr(s, "user_agent", None)} for s in rows]


def revoke(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID, session_id: uuid.UUID | None) -> int:
    """Close one session, or every session of this person in this organisation (session_id=None)."""
    _member(db, tenant_id, user_id)
    q = update(UserSession).where(UserSession.user_id == user_id, UserSession.tenant_id == tenant_id,
                                  UserSession.revoked_at.is_(None))
    if session_id is not None:
        q = q.where(UserSession.id == session_id)
    return db.execute(q.values(revoked_at=datetime.now(UTC))).rowcount or 0


def active_session_counts(db: Session, tenant_id: uuid.UUID) -> dict[uuid.UUID, int]:
    now = datetime.now(UTC)
    return dict(db.execute(select(UserSession.user_id, func.count()).where(
        UserSession.tenant_id == tenant_id, UserSession.revoked_at.is_(None), UserSession.expires_at > now)
        .group_by(UserSession.user_id)).all())


def phone_counts(db: Session, tenant_id: uuid.UUID) -> dict[uuid.UUID, int]:
    """Phones enrolled in the mobile app, per member."""
    return dict(db.execute(select(MobileDevice.user_id, func.count()).join(UserTenant, UserTenant.user_id == MobileDevice.user_id)
                           .where(UserTenant.tenant_id == tenant_id, MobileDevice.revoked_at.is_(None))
                           .group_by(MobileDevice.user_id)).all())


def reset_phones(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID) -> tuple[User, int]:
    """Lost or replaced phone: forget every enrolled phone, so the person can sign in and enrol a new one."""
    from app.services import approval_service

    user = _member(db, tenant_id, user_id)
    n = approval_service.revoke_devices(db, user_id)
    if n:
        approval_service.notify_reset(user)
    return user, n


def unlock(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID) -> User:
    """Lift a lock-out (wrong passwords) and the short login rate limit for this address."""
    user = _member(db, tenant_id, user_id)
    user.locked_until, user.failed_login_count = None, 0
    clear(f"login:email:{user.email}")
    db.flush()
    return user


# ------------------------------------------------------------------ per-user module licences
def _per_user_modules(db: Session, tenant_id: uuid.UUID) -> set[str]:
    enabled = {m for m, on in enabled_modules(db, tenant_id).items() if on}
    priced = set(db.scalars(select(ModulePrice.module).where(ModulePrice.is_active, ModulePrice.billing_mode == "per_user")))
    return enabled & priced


def seats(db: Session, tenant_id: uuid.UUID) -> list[dict]:
    """For each per-user module of the organisation: seats bought (running) and seats assigned."""
    modules = _per_user_modules(db, tenant_id)
    today = date.today()
    bought = dict(db.execute(
        select(BillingEntry.module, func.coalesce(func.sum(BillingEntry.quantity), 0))
        .join(LicenceRequest, LicenceRequest.id == BillingEntry.request_id)
        .where(BillingEntry.tenant_id == tenant_id, LicenceRequest.billing_mode == "per_user", BillingEntry.period_end >= today)
        .group_by(BillingEntry.module)).all())
    used = dict(db.execute(select(UserModuleLicence.module, func.count()).where(UserModuleLicence.tenant_id == tenant_id)
                           .group_by(UserModuleLicence.module)).all())
    return [{"module": m, "label": MODULES.get(m, {}).get("label", m), "purchased": int(bought.get(m, 0)),
             "assigned": int(used.get(m, 0))} for m in sorted(modules)]


def licences_by_user(db: Session, tenant_id: uuid.UUID) -> dict[uuid.UUID, list[str]]:
    out: dict[uuid.UUID, list[str]] = {}
    for uid, mod in db.execute(select(UserModuleLicence.user_id, UserModuleLicence.module).where(UserModuleLicence.tenant_id == tenant_id)):
        out.setdefault(uid, []).append(mod)
    return out


def set_licences(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID, modules: list[str], actor_id: uuid.UUID) -> list[str]:
    _member(db, tenant_id, user_id)
    allowed = {s["module"]: s for s in seats(db, tenant_id)}
    wanted = set(modules)
    unknown = wanted - set(allowed)
    if unknown:
        raise ValidationFailed("These modules are not sold per user in this organisation", code="module_not_per_user",
                               details={"modules": sorted(unknown)})
    current = {lic.module: lic for lic in db.scalars(select(UserModuleLicence).where(
        UserModuleLicence.tenant_id == tenant_id, UserModuleLicence.user_id == user_id))}
    for m in set(current) - wanted:
        db.delete(current[m])
    db.flush()
    for m in sorted(wanted - set(current)):
        s = allowed[m]
        if s["assigned"] >= s["purchased"]:
            raise Conflict(f"No seat left for {s['label']}", code="no_seat_left",
                           details={"module": m, "purchased": s["purchased"]})
        db.add(UserModuleLicence(tenant_id=tenant_id, user_id=user_id, module=m, assigned_by=actor_id))
        s["assigned"] += 1
    db.flush()
    return sorted(wanted)


def holds_licence(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID, module: str) -> bool:
    """True when the module is not sold per user here, or when the person holds a seat."""
    if module not in _per_user_modules(db, tenant_id):
        return True
    has_seats = next((s for s in seats(db, tenant_id) if s["module"] == module), {"purchased": 0})["purchased"] > 0
    if not has_seats:  # no per-user seats bought: the module stays open to everyone, as before
        return True
    return db.scalar(select(UserModuleLicence.id).where(UserModuleLicence.tenant_id == tenant_id,
                                                        UserModuleLicence.user_id == user_id,
                                                        UserModuleLicence.module == module)) is not None
