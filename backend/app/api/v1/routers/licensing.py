"""Licence requests (member → tenant admin → Pilot), module price list (Pilot) and billing ledger.

* Every member sees every request of the organisation; the tenant administrator validates first;
  the Pilot then approves, which enables the module (or adds user seats) and writes a billing line.
* Prices are yearly, either per user or per tenant, set by the Pilot for each module.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import Conflict, NotFound, ValidationFailed
from app.database.session import get_db, set_session_tenant
from app.models import (
    BillingEntry,
    LicenceRequest,
    ModulePrice,
    Role,
    Tenant,
    User,
    UserRole,
)
from app.repositories.base import get_owned
from app.security.context import Principal, require, require_platform
from app.services import license_service
from app.services.notification_service import notify

router = APIRouter(tags=["Licences & billing"])
TENANT_ADMIN = "tenant_settings:administer"


def module_label(code: str) -> str:
    return "Licences utilisateurs supplémentaires" if code == "users" else license_service.MODULES.get(code, {}).get("label", code)


def _price_out(p: ModulePrice | None, code: str) -> dict[str, Any]:
    return {"module": code, "label": module_label(code), "billing_mode": p.billing_mode if p else None,
            "unit_price_cents": p.unit_price_cents if p else None, "currency": p.currency if p else "EUR",
            "is_active": p.is_active if p else False, "description": p.description if p else None}


def _request_out(db: Session, r: LicenceRequest, names: dict[uuid.UUID, str] | None = None,
                 tenant_name: str | None = None) -> dict[str, Any]:
    names = names or {}
    return {"id": str(r.id), "tenant_id": str(r.tenant_id), "tenant": tenant_name, "module": r.module,
            "module_label": module_label(r.module), "quantity": r.quantity, "billing_mode": r.billing_mode,
            "unit_price_cents": r.unit_price_cents, "annual_amount_cents": r.annual_amount_cents, "currency": r.currency,
            "comment": r.comment, "status": r.status, "requested_by_name": names.get(r.requested_by),
            "admin_decided_by_name": names.get(r.admin_decided_by) if r.admin_decided_by else None,
            "admin_decided_at": r.admin_decided_at, "admin_comment": r.admin_comment,
            "pilot_decided_at": r.pilot_decided_at, "pilot_comment": r.pilot_comment, "created_at": r.created_at}


def _names(db: Session, rows: list[LicenceRequest]) -> dict[uuid.UUID, str]:
    ids = {i for r in rows for i in (r.requested_by, r.admin_decided_by, r.pilot_decided_by) if i}
    return dict(db.execute(select(User.id, User.full_name).where(User.id.in_(ids))).all()) if ids else {}


def _tenant_admins(db: Session, tenant_id: uuid.UUID) -> list[uuid.UUID]:
    return list(db.scalars(select(UserRole.user_id).join(Role, Role.id == UserRole.role_id)
                           .where(UserRole.tenant_id == tenant_id, Role.code == "tenant_admin")))


# ------------------------------------------------------------------ members
class RequestIn(BaseModel):
    module: str
    quantity: int = Field(default=1, ge=1, le=100_000)
    comment: str | None = Field(default=None, max_length=2000)


class Decision(BaseModel):
    approve: bool
    comment: str | None = Field(default=None, max_length=2000)


@router.get("/licences/catalogue")
def catalogue(p: Principal = Depends(require()), db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    prices = {x.module: x for x in db.scalars(select(ModulePrice).where(ModulePrice.is_active.is_(True)))}
    enabled = license_service.enabled_modules(db, p.tenant_id)
    out = []
    for code, price in prices.items():
        item = _price_out(price, code)
        item["enabled"] = True if code == "users" else enabled.get(code, False)
        out.append(item)
    return sorted(out, key=lambda x: x["label"])


@router.post("/licences/requests", status_code=201)
def create_request(body: RequestIn, p: Principal = Depends(require()), db: Session = Depends(get_db)) -> dict[str, Any]:
    price = db.scalar(select(ModulePrice).where(ModulePrice.module == body.module, ModulePrice.is_active.is_(True)))
    if price is None:
        raise ValidationFailed("This module has no price: it cannot be requested yet", code="module_not_for_sale")
    qty = body.quantity if price.billing_mode == "per_user" else 1
    r = LicenceRequest(tenant_id=p.tenant_id, requested_by=p.user.id, module=body.module, quantity=qty,
                       billing_mode=price.billing_mode, unit_price_cents=price.unit_price_cents,
                       annual_amount_cents=price.unit_price_cents * qty, currency=price.currency, comment=body.comment)
    db.add(r)
    db.flush()
    notify(db, p.tenant_id, [a for a in _tenant_admins(db, p.tenant_id) if a != p.user.id], kind="licence_request",
           title=f"Demande de licence : {module_label(r.module)}", body=f"{p.user.full_name} demande {qty} licence(s).",
           link="/licences")
    p.audit(db, "licence.requested", resource_type="licence_request", resource_id=r.id,
            details={"module": r.module, "quantity": qty, "annual_amount_cents": r.annual_amount_cents})
    db.commit()
    return _request_out(db, r, _names(db, [r]))


@router.get("/licences/requests")
def list_requests(p: Principal = Depends(require()), db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    rows = list(db.scalars(select(LicenceRequest).where(LicenceRequest.tenant_id == p.tenant_id)
                           .order_by(LicenceRequest.created_at.desc()).limit(300)))
    names = _names(db, rows)
    return [_request_out(db, r, names) for r in rows]


@router.post("/licences/requests/{request_id}/admin-decision")
def admin_decision(request_id: uuid.UUID, body: Decision, p: Principal = Depends(require(TENANT_ADMIN)),
                   db: Session = Depends(get_db)) -> dict[str, Any]:
    r = get_owned(db, LicenceRequest, p.tenant_id, request_id, label="Request")
    if r.status != "pending_admin":
        raise Conflict("This request is not waiting for the administrator", code="request_closed")
    r.status = "pending_pilot" if body.approve else "rejected_admin"
    r.admin_decided_by, r.admin_decided_at, r.admin_comment = p.user.id, datetime.now(UTC), body.comment
    notify(db, p.tenant_id, [r.requested_by], kind="licence_request",
           title=f"Demande {'transmise au fournisseur' if body.approve else 'refusée'} : {module_label(r.module)}",
           body=body.comment, link="/licences")
    p.audit(db, "licence.admin_" + ("approved" if body.approve else "rejected"), resource_type="licence_request",
            resource_id=r.id, details={"comment": body.comment})
    db.commit()
    return _request_out(db, r, _names(db, [r]))


@router.get("/licences/billing")
def tenant_billing(p: Principal = Depends(require(TENANT_ADMIN)), db: Session = Depends(get_db)) -> dict[str, Any]:
    return _billing(db, p.tenant_id)


def _billing(db: Session, tenant_id: uuid.UUID | None) -> dict[str, Any]:
    stmt = select(BillingEntry).order_by(BillingEntry.created_at.desc())
    if tenant_id:
        stmt = stmt.where(BillingEntry.tenant_id == tenant_id)
    rows = db.scalars(stmt.limit(500)).all()
    today = date.today()
    tenants = dict(db.execute(select(Tenant.id, Tenant.name)).all()) if tenant_id is None else {}
    active = [e for e in rows if e.period_start <= today <= e.period_end]
    return {
        "annual_total_cents": sum(e.amount_cents for e in active),
        "currency": rows[0].currency if rows else "EUR",
        "entries": [{"id": str(e.id), "tenant": tenants.get(e.tenant_id), "tenant_id": str(e.tenant_id), "module": e.module,
                     "description": e.description, "quantity": e.quantity, "unit_price_cents": e.unit_price_cents,
                     "amount_cents": e.amount_cents, "currency": e.currency, "period_start": e.period_start,
                     "period_end": e.period_end, "active": e in active, "created_at": e.created_at} for e in rows],
    }


# ------------------------------------------------------------------ Pilot
PILOT_READ, PILOT_ADMIN = require_platform("platform:read"), require_platform("platform:administer")


class PriceIn(BaseModel):
    billing_mode: Literal["per_user", "per_tenant"]
    unit_price_cents: int = Field(ge=0, le=10**10)
    currency: str = Field(default="EUR", pattern=r"^[A-Z]{3}$")
    is_active: bool = True
    description: str | None = Field(default=None, max_length=500)


@router.get("/platform/prices")
def list_prices(_: Principal = Depends(PILOT_READ), db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    set_session_tenant(db, None, bypass_rls=True)
    prices = {x.module: x for x in db.scalars(select(ModulePrice))}
    return [_price_out(prices.get(code), code) for code in ["users", *license_service.MODULES]]


@router.put("/platform/prices/{module}")
def set_price(module: str, body: PriceIn, p: Principal = Depends(PILOT_ADMIN), db: Session = Depends(get_db)) -> dict[str, Any]:
    if module != "users" and module not in license_service.MODULES:
        raise NotFound("Unknown module")
    set_session_tenant(db, None, bypass_rls=True)
    price = db.scalar(select(ModulePrice).where(ModulePrice.module == module))
    if price is None:
        price = ModulePrice(module=module, billing_mode=body.billing_mode, unit_price_cents=body.unit_price_cents)
        db.add(price)
    price.billing_mode, price.unit_price_cents = body.billing_mode, body.unit_price_cents
    price.currency, price.is_active, price.description = body.currency, body.is_active, body.description
    db.flush()
    p.audit(db, "platform.price_set", tenant_id=None, resource_type="module_price", resource_id=price.id,
            details={"module": module, **body.model_dump()})
    return _price_out(price, module)


@router.get("/platform/licence-requests")
def pilot_requests(status: str | None = None, _: Principal = Depends(PILOT_READ),
                   db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    set_session_tenant(db, None, bypass_rls=True)
    stmt = select(LicenceRequest).order_by(LicenceRequest.created_at.desc())
    if status:
        stmt = stmt.where(LicenceRequest.status == status)
    rows = list(db.scalars(stmt.limit(500)))
    names = _names(db, rows)
    tenants = dict(db.execute(select(Tenant.id, Tenant.name)).all())
    return [_request_out(db, r, names, tenants.get(r.tenant_id)) for r in rows]


@router.post("/platform/licence-requests/{request_id}/decision")
def pilot_decision(request_id: uuid.UUID, body: Decision, p: Principal = Depends(PILOT_ADMIN),
                   db: Session = Depends(get_db)) -> dict[str, Any]:
    set_session_tenant(db, None, bypass_rls=True)
    r = db.get(LicenceRequest, request_id)
    if r is None:
        raise NotFound("Request not found")
    if r.status != "pending_pilot":
        raise Conflict("This request is not waiting for the Pilot (the tenant administrator must validate first)",
                       code="request_not_validated")
    now = datetime.now(UTC)
    r.status = "approved" if body.approve else "rejected_pilot"
    r.pilot_decided_by, r.pilot_decided_at, r.pilot_comment = p.user.id, now, body.comment
    tenant = db.get(Tenant, r.tenant_id)
    assert tenant is not None
    if body.approve:
        if r.module == "users":
            license_service.grant(db, tenant, metric="users", quantity=r.quantity, granted_by=p.user.id,
                                  reason=f"Demande {r.id}", expires_at=now + timedelta(days=365))
        else:
            license_service.set_modules(db, tenant.id, {r.module: True})
        start = now.date()
        db.add(BillingEntry(tenant_id=tenant.id, request_id=r.id, module=r.module,
                            description=f"{module_label(r.module)} — {r.quantity} {'utilisateur(s)' if r.billing_mode == 'per_user' else 'organisation'}",
                            quantity=r.quantity, unit_price_cents=r.unit_price_cents, amount_cents=r.annual_amount_cents,
                            currency=r.currency, period_start=start, period_end=start + timedelta(days=364)))
    notify(db, r.tenant_id, list({r.requested_by, *_tenant_admins(db, r.tenant_id)}), kind="licence_request",
           title=f"Licence {'accordée' if body.approve else 'refusée'} : {module_label(r.module)}", body=body.comment,
           link="/licences")
    p.audit(db, "platform.licence_request_" + ("approved" if body.approve else "rejected"), tenant_id=None,
            resource_type="licence_request", resource_id=r.id, details={"tenant": tenant.slug, "module": r.module})
    return _request_out(db, r, _names(db, [r]), tenant.name)


@router.get("/platform/billing")
def pilot_billing(tenant_id: uuid.UUID | None = None, _: Principal = Depends(PILOT_READ),
                  db: Session = Depends(get_db)) -> dict[str, Any]:
    set_session_tenant(db, None, bypass_rls=True)
    out = _billing(db, tenant_id)
    out["pending_requests"] = db.scalar(select(func.count()).select_from(LicenceRequest)
                                        .where(LicenceRequest.status == "pending_pilot")) or 0
    return out
