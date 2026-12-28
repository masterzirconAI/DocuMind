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


MODULE_HELP = license_service.MODULE_HELP


def module_label(code: str) -> str:
    return "Licences utilisateurs supplémentaires" if code == "users" else license_service.MODULES.get(code, {}).get("label", code)


def _price_out(p: ModulePrice | None, code: str) -> dict[str, Any]:
    info = license_service.MODULES.get(code, {})
    return {"module": code, "label": module_label(code), "billing_mode": p.billing_mode if p else None,
            "unit_price_cents": p.unit_price_cents if p else None, "currency": p.currency if p else "EUR",
            "is_active": p.is_active if p else False, "description": p.description if p else None,
            "explanation": (p.description if p and p.description else None) or MODULE_HELP.get(code, ""),
            "group": "Utilisateurs" if code == "users" else info.get("group", "Autres"),
            "parent": info.get("parent"), "parent_label": module_label(info["parent"]) if info.get("parent") else None}


def _request_out(db: Session, r: LicenceRequest, names: dict[uuid.UUID, str] | None = None,
                 tenant_name: str | None = None) -> dict[str, Any]:
    names = names or {}
    return {"id": str(r.id), "cart_id": str(r.cart_id) if r.cart_id else None, "tenant_id": str(r.tenant_id), "tenant": tenant_name, "module": r.module,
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
def catalogue(p: Principal = Depends(require()), db: Session = Depends(get_db, scope="function")) -> list[dict[str, Any]]:
    prices = {x.module: x for x in db.scalars(select(ModulePrice).where(ModulePrice.is_active.is_(True)))}
    enabled = license_service.enabled_modules(db, p.tenant_id)
    pending = set(db.scalars(select(LicenceRequest.module).where(
        LicenceRequest.tenant_id == p.tenant_id, LicenceRequest.status.in_(("pending_admin", "pending_pilot")))))
    out = []
    for code, price in prices.items():
        item = _price_out(price, code)
        item["enabled"] = False if code == "users" else enabled.get(code, False)
        item["pending"] = code in pending
        out.append(item)
    order = ["Utilisateurs", "Socle", "Collaboration", "Intelligence", "Métier", "Intégrations", "Sécurité", "Services", "Autres"]
    return sorted(out, key=lambda x: (order.index(x["group"]) if x["group"] in order else 99, x["label"]))


@router.post("/licences/requests", status_code=201)
def create_request(body: RequestIn, p: Principal = Depends(require()), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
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


class CartItemIn(BaseModel):
    module: str = Field(min_length=1, max_length=60)
    quantity: int = Field(default=1, ge=1, le=100_000)


class CartIn(BaseModel):
    items: list[CartItemIn] = Field(min_length=1, max_length=30)
    comment: str | None = Field(default=None, max_length=2000)


@router.post("/licences/cart", status_code=201)
def submit_cart(body: CartIn, p: Principal = Depends(require()), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    """A basket of licences. Sent by the administrator, it goes straight to the Pilot (the administrator's
    validation is the submission itself); sent by another member, it waits for the administrator first."""
    merged: dict[str, int] = {}
    for it in body.items:
        merged[it.module] = merged.get(it.module, 0) + it.quantity
    prices = {x.module: x for x in db.scalars(select(ModulePrice).where(ModulePrice.module.in_(merged), ModulePrice.is_active.is_(True)))}
    missing = [m for m in merged if m not in prices]
    if missing:
        raise ValidationFailed(f"Not for sale: {', '.join(missing)}", code="module_not_for_sale")
    enabled = license_service.enabled_modules(db, p.tenant_id)
    active = [module_label(m) for m in merged if m != "users" and enabled.get(m)]
    if active:
        raise ValidationFailed(f"Déjà actif dans votre organisation : {', '.join(active)}", code="module_already_enabled")
    admin = p.can(TENANT_ADMIN)
    cart_id, now = uuid.uuid4(), datetime.now(UTC)
    rows: list[LicenceRequest] = []
    for module, qty in merged.items():
        price = prices[module]
        q = qty if price.billing_mode == "per_user" else 1
        r = LicenceRequest(tenant_id=p.tenant_id, requested_by=p.user.id, cart_id=cart_id, module=module, quantity=q,
                           billing_mode=price.billing_mode, unit_price_cents=price.unit_price_cents,
                           annual_amount_cents=price.unit_price_cents * q, currency=price.currency, comment=body.comment)
        if admin:
            r.status, r.admin_decided_by, r.admin_decided_at = "pending_pilot", p.user.id, now
            r.admin_comment = "Panier validé par l'administrateur"
        db.add(r)
        rows.append(r)
    db.flush()
    totals: dict[str, int] = {}
    for r in rows:
        totals[r.currency] = totals.get(r.currency, 0) + r.annual_amount_cents
    total_text = " + ".join(f"{v / 100:.2f} {c}" for c, v in totals.items())
    if not admin:
        notify(db, p.tenant_id, [a for a in _tenant_admins(db, p.tenant_id) if a != p.user.id], kind="licence_request",
               title=f"Panier de licences ({len(rows)} ligne(s))", body=f"{p.user.full_name} demande {total_text} par an.",
               link="/licences")
    p.audit(db, "licence.cart_submitted", resource_type="licence_cart", resource_id=cart_id,
            details={"lines": [{"module": r.module, "quantity": r.quantity, "annual_amount_cents": r.annual_amount_cents} for r in rows],
                     "totals": totals, "to": "pilot" if admin else "admin"})
    db.commit()
    names = _names(db, rows)
    return {"cart_id": str(cart_id), "status": "pending_pilot" if admin else "pending_admin", "totals_cents": totals,
            "items": [_request_out(db, r, names) for r in rows]}


def _cart_rows(db: Session, tenant_id: uuid.UUID | None, cart_id: uuid.UUID, status: str) -> list[LicenceRequest]:
    stmt = select(LicenceRequest).where(LicenceRequest.cart_id == cart_id, LicenceRequest.status == status)
    if tenant_id is not None:
        stmt = stmt.where(LicenceRequest.tenant_id == tenant_id)
    rows = list(db.scalars(stmt))
    if not rows:
        raise Conflict("Nothing in this basket is waiting for this decision", code="cart_closed")
    return rows


@router.post("/licences/carts/{cart_id}/admin-decision")
def admin_cart_decision(cart_id: uuid.UUID, body: Decision, p: Principal = Depends(require(TENANT_ADMIN)),
                        db: Session = Depends(get_db, scope="function")) -> list[dict[str, Any]]:
    rows = _cart_rows(db, p.tenant_id, cart_id, "pending_admin")
    now = datetime.now(UTC)
    for r in rows:
        r.status = "pending_pilot" if body.approve else "rejected_admin"
        r.admin_decided_by, r.admin_decided_at, r.admin_comment = p.user.id, now, body.comment
    notify(db, p.tenant_id, list({r.requested_by for r in rows}), kind="licence_request",
           title=f"Panier {'transmis au fournisseur' if body.approve else 'refusé'} ({len(rows)} ligne(s))", body=body.comment, link="/licences")
    p.audit(db, "licence.cart_admin_" + ("approved" if body.approve else "rejected"), resource_type="licence_cart",
            resource_id=cart_id, details={"comment": body.comment, "lines": len(rows)})
    db.commit()
    names = _names(db, rows)
    return [_request_out(db, r, names) for r in rows]


@router.post("/licences/carts/{cart_id}/cancel")
def cancel_cart(cart_id: uuid.UUID, p: Principal = Depends(require()), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    """The requester (or an administrator) withdraws a basket that the Pilot has not decided yet."""
    rows = list(db.scalars(select(LicenceRequest).where(LicenceRequest.tenant_id == p.tenant_id, LicenceRequest.cart_id == cart_id,
                                                        LicenceRequest.status.in_(("pending_admin", "pending_pilot")))))
    if not rows:
        raise Conflict("Nothing left to cancel in this basket", code="cart_closed")
    if not p.can(TENANT_ADMIN) and any(r.requested_by != p.user.id for r in rows):
        raise Conflict("Only the requester or an administrator can cancel this basket", code="not_requester")
    for r in rows:
        r.status = "cancelled"
    p.audit(db, "licence.cart_cancelled", resource_type="licence_cart", resource_id=cart_id, details={"lines": len(rows)})
    db.commit()
    return {"cancelled": len(rows)}


@router.get("/licences/requests")
def list_requests(p: Principal = Depends(require()), db: Session = Depends(get_db, scope="function")) -> list[dict[str, Any]]:
    rows = list(db.scalars(select(LicenceRequest).where(LicenceRequest.tenant_id == p.tenant_id)
                           .order_by(LicenceRequest.created_at.desc()).limit(300)))
    names = _names(db, rows)
    return [_request_out(db, r, names) for r in rows]


@router.post("/licences/requests/{request_id}/admin-decision")
def admin_decision(request_id: uuid.UUID, body: Decision, p: Principal = Depends(require(TENANT_ADMIN)),
                   db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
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
def tenant_billing(p: Principal = Depends(require(TENANT_ADMIN)), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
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
def list_prices(_: Principal = Depends(PILOT_READ), db: Session = Depends(get_db, scope="function")) -> list[dict[str, Any]]:
    set_session_tenant(db, None, bypass_rls=True)
    prices = {x.module: x for x in db.scalars(select(ModulePrice))}
    return [_price_out(prices.get(code), code) for code in ["users", *license_service.MODULES]]


@router.put("/platform/prices/{module}")
def set_price(module: str, body: PriceIn, p: Principal = Depends(PILOT_ADMIN), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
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
                   db: Session = Depends(get_db, scope="function")) -> list[dict[str, Any]]:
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
                   db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    set_session_tenant(db, None, bypass_rls=True)
    r = db.get(LicenceRequest, request_id)
    if r is None:
        raise NotFound("Request not found")
    if r.status != "pending_pilot":
        raise Conflict("This request is not waiting for the Pilot (the tenant administrator must validate first)",
                       code="request_not_validated")
    return _pilot_decide(db, p, r, body, notify_people=True)


@router.post("/platform/licence-carts/{cart_id}/decision")
def pilot_cart_decision(cart_id: uuid.UUID, body: Decision, p: Principal = Depends(PILOT_ADMIN),
                        db: Session = Depends(get_db, scope="function")) -> list[dict[str, Any]]:
    """Grant (or refuse) every line of a basket at once: modules enabled, seats added, one billing line each."""
    set_session_tenant(db, None, bypass_rls=True)
    rows = _cart_rows(db, None, cart_id, "pending_pilot")
    out = [_pilot_decide(db, p, r, body, notify_people=False) for r in rows]
    r0 = rows[0]
    total = sum(r.annual_amount_cents for r in rows)
    notify(db, r0.tenant_id, list({*(r.requested_by for r in rows), *_tenant_admins(db, r0.tenant_id)}), kind="licence_request",
           title=f"Panier de licences {'accordé' if body.approve else 'refusé'} ({len(rows)} ligne(s))",
           body=body.comment or (f"{total / 100:.2f} {r0.currency} par an" if body.approve else None), link="/licences")
    return out


def _pilot_decide(db: Session, p: Principal, r: LicenceRequest, body: Decision, *, notify_people: bool) -> dict[str, Any]:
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
    if notify_people:
        notify(db, r.tenant_id, list({r.requested_by, *_tenant_admins(db, r.tenant_id)}), kind="licence_request",
               title=f"Licence {'accordée' if body.approve else 'refusée'} : {module_label(r.module)}", body=body.comment,
               link="/licences")
    p.audit(db, "platform.licence_request_" + ("approved" if body.approve else "rejected"), tenant_id=None,
            resource_type="licence_request", resource_id=r.id, details={"tenant": tenant.slug, "module": r.module})
    return _request_out(db, r, _names(db, [r]), tenant.name)


@router.get("/platform/billing")
def pilot_billing(tenant_id: uuid.UUID | None = None, _: Principal = Depends(PILOT_READ),
                  db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    set_session_tenant(db, None, bypass_rls=True)
    out = _billing(db, tenant_id)
    out["pending_requests"] = db.scalar(select(func.count()).select_from(LicenceRequest)
                                        .where(LicenceRequest.status == "pending_pilot")) or 0
    return out


# ------------------------------------------------------------------ invoices
class SellerIn(BaseModel):
    name: str = Field(default="", max_length=200)
    address: str = Field(default="", max_length=1000)
    vat_number: str = Field(default="", max_length=40)
    registration: str = Field(default="", max_length=200, description="SIRET / RCS / capital…")
    email: str = Field(default="", max_length=320)
    iban: str = Field(default="", max_length=60)
    vat_rate: float = Field(default=20.0, ge=0, le=50)
    payment_days: int = Field(default=30, ge=0, le=120)
    prefix: str = Field(default="DM", pattern=r"^[A-Z]{1,6}$")
    legal_mentions: str = Field(default="", max_length=2000)


class BuyerIn(BaseModel):
    name: str = Field(default="", max_length=200)
    address: str = Field(default="", max_length=1000)
    vat_number: str = Field(default="", max_length=40)
    email: str = Field(default="", max_length=320)


class IssueIn(BaseModel):
    tenant_id: uuid.UUID
    entry_ids: list[uuid.UUID] | None = None


class InvoiceStatusIn(BaseModel):
    status: Literal["paid", "cancelled"]


def _pdf_response(inv: Any) -> Any:
    from fastapi.responses import Response

    from app.services.invoice_service import render_pdf

    return Response(render_pdf(inv), media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="facture-{inv.number}.pdf"'})


@router.get("/licences/billing-profile")
def get_buyer(p: Principal = Depends(require(TENANT_ADMIN)), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    from app.services.invoice_service import buyer

    return buyer(db, p.tenant_id)


@router.put("/licences/billing-profile")
def put_buyer(body: BuyerIn, p: Principal = Depends(require(TENANT_ADMIN)), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    from app.services.invoice_service import set_buyer

    out = set_buyer(db, p.tenant_id, body.model_dump())
    p.audit(db, "billing.profile_updated", resource_type="settings", resource_id="billing.profile")
    db.commit()
    return out


@router.get("/licences/invoices")
def tenant_invoices(p: Principal = Depends(require(TENANT_ADMIN)), db: Session = Depends(get_db, scope="function")) -> list[dict[str, Any]]:
    from app.models import Invoice
    from app.services.invoice_service import out

    return [out(i) for i in db.scalars(select(Invoice).where(Invoice.tenant_id == p.tenant_id).order_by(Invoice.issued_on.desc(), Invoice.number.desc()))]


@router.get("/licences/invoices/{invoice_id}/pdf")
def tenant_invoice_pdf(invoice_id: uuid.UUID, p: Principal = Depends(require(TENANT_ADMIN)), db: Session = Depends(get_db, scope="function")) -> Any:
    from app.models import Invoice

    return _pdf_response(get_owned(db, Invoice, p.tenant_id, invoice_id, label="Invoice"))


@router.get("/platform/billing/seller")
def get_seller(_: Principal = Depends(PILOT_READ), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    from app.services.invoice_service import seller

    set_session_tenant(db, None, bypass_rls=True)
    return seller(db)


@router.put("/platform/billing/seller")
def put_seller(body: SellerIn, p: Principal = Depends(PILOT_ADMIN), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    from app.services.invoice_service import set_seller

    set_session_tenant(db, None, bypass_rls=True)
    out = set_seller(db, body.model_dump())
    p.audit(db, "platform.seller_updated", tenant_id=None, resource_type="settings", resource_id="billing.seller")
    return out


@router.get("/platform/invoices")
def pilot_invoices(tenant_id: uuid.UUID | None = None, _: Principal = Depends(PILOT_READ), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    from app.models import BillingEntry, Invoice
    from app.services.invoice_service import out

    set_session_tenant(db, None, bypass_rls=True)
    stmt = select(Invoice).order_by(Invoice.issued_on.desc(), Invoice.number.desc())
    if tenant_id:
        stmt = stmt.where(Invoice.tenant_id == tenant_id)
    names = dict(db.execute(select(Tenant.id, Tenant.name)).all())
    pending = db.execute(select(BillingEntry.tenant_id, func.count(), func.sum(BillingEntry.amount_cents))
                         .where(BillingEntry.invoice_id.is_(None)).group_by(BillingEntry.tenant_id)).all()
    return {"invoices": [out(i, names.get(i.tenant_id)) for i in db.scalars(stmt.limit(1000))],
            "to_invoice": [{"tenant_id": str(t), "tenant": names.get(t), "lines": n, "amount_cents": int(a or 0)} for t, n, a in pending]}


@router.post("/platform/invoices", status_code=201)
def pilot_issue(body: IssueIn, p: Principal = Depends(PILOT_ADMIN), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    from app.services.invoice_service import issue, out

    set_session_tenant(db, None, bypass_rls=True)
    if db.get(Tenant, body.tenant_id) is None:
        raise NotFound("Tenant not found")
    inv = issue(db, body.tenant_id, body.entry_ids)
    p.audit(db, "platform.invoice_issued", tenant_id=None, resource_type="invoice", resource_id=inv.id,
            details={"number": inv.number, "tenant_id": str(inv.tenant_id), "total_cents": inv.total_cents})
    admins = _tenant_admins(db, inv.tenant_id)
    if admins:
        notify(db, inv.tenant_id, admins, kind="invoice", title=f"Nouvelle facture {inv.number}",
               body=f"Montant TTC : {inv.total_cents / 100:.2f} {inv.currency}", link="/licences")
    return out(inv)


@router.post("/platform/invoices/{invoice_id}/status")
def pilot_invoice_status(invoice_id: uuid.UUID, body: InvoiceStatusIn, p: Principal = Depends(PILOT_ADMIN),
                         db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    from app.models import Invoice
    from app.services.invoice_service import out, set_status

    set_session_tenant(db, None, bypass_rls=True)
    inv = db.get(Invoice, invoice_id)
    if inv is None:
        raise NotFound("Invoice not found")
    set_status(db, inv, body.status)
    p.audit(db, f"platform.invoice_{body.status}", tenant_id=None, resource_type="invoice", resource_id=inv.id,
            details={"number": inv.number})
    return out(inv)


@router.get("/platform/invoices/{invoice_id}/pdf")
def pilot_invoice_pdf(invoice_id: uuid.UUID, _: Principal = Depends(PILOT_READ), db: Session = Depends(get_db, scope="function")) -> Any:
    from app.models import Invoice

    set_session_tenant(db, None, bypass_rls=True)
    inv = db.get(Invoice, invoice_id)
    if inv is None:
        raise NotFound("Invoice not found")
    return _pdf_response(inv)
