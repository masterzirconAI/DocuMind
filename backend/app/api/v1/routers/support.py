"""Support tickets.

* Tenant side (module ``support`` enabled by the Pilot): any member can report an anomaly from any module,
  with an editable pre-synthesis (recent errors, page, browser…). Members see their tickets, tenant admins
  see all the tickets of the organisation.
* Support side (platform roles ``super_admin`` / ``support_admin``): every tenant's tickets, open / closed
  queues, replies, status, assignment, and a read-only view of a tenant's documents to investigate (audited).
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import Forbidden, NotFound
from app.database.session import get_db, set_session_tenant
from app.models import Document, PlatformRole, SupportMessage, SupportTicket, Tenant, User
from app.repositories.base import get_owned
from app.security.context import Principal, require, require_platform
from app.services.license_service import check_module, require_module
from app.services.notification_service import notify

router = APIRouter(tags=["Support"])
OPEN = ("open", "in_progress", "waiting")


class TicketIn(BaseModel):
    module: str = Field(min_length=1, max_length=60)
    title: str = Field(min_length=3, max_length=200)
    description: str = Field(min_length=3, max_length=10_000)
    context: list[str] = Field(default_factory=list, max_length=60)
    priority: Literal["low", "normal", "high", "urgent"] = "normal"


class MessageIn(BaseModel):
    body: str = Field(min_length=1, max_length=10_000)


class TicketUpdate(BaseModel):
    status: Literal["open", "in_progress", "waiting", "resolved", "closed"] | None = None
    priority: Literal["low", "normal", "high", "urgent"] | None = None
    assigned_to: uuid.UUID | None = None


def _out(db: Session, t: SupportTicket, *, messages: bool = False, tenant_name: str | None = None) -> dict[str, Any]:
    ids = {t.created_by, t.assigned_to} | ({m.author_id for m in t.messages} if messages else set())
    names = dict(db.execute(select(User.id, User.full_name).where(User.id.in_([i for i in ids if i]))).all())
    out = {"id": str(t.id), "number": t.number, "tenant_id": str(t.tenant_id), "tenant": tenant_name, "module": t.module,
           "title": t.title, "description": t.description, "context": t.context, "priority": t.priority,
           "status": t.status, "created_by_name": names.get(t.created_by),
           "assigned_to_name": names.get(t.assigned_to) if t.assigned_to else None,
           "created_at": t.created_at, "updated_at": t.updated_at, "closed_at": t.closed_at,
           "message_count": len(t.messages)}
    if messages:
        out["messages"] = [{"id": str(m.id), "body": m.body, "from_support": m.from_support,
                            "author_name": names.get(m.author_id), "created_at": m.created_at} for m in t.messages]
    return out


def _support_users(db: Session) -> list[uuid.UUID]:
    return list(db.scalars(select(User.id).where(User.platform_role.in_([PlatformRole.super_admin, PlatformRole.support_admin]),
                                                 User.is_active.is_(True))))


# ------------------------------------------------------------------ tenant side
@router.post("/support/tickets", status_code=201, dependencies=[Depends(require_module("support"))])
def create_ticket(body: TicketIn, p: Principal = Depends(require()), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    number = (db.scalar(select(func.max(SupportTicket.number)).where(SupportTicket.tenant_id == p.tenant_id)) or 0) + 1
    t = SupportTicket(tenant_id=p.tenant_id, number=number, created_by=p.user.id, module=body.module, title=body.title,
                      description=body.description, context=[c[:1000] for c in body.context], priority=body.priority)
    db.add(t)
    db.flush()
    p.audit(db, "support.ticket_created", resource_type="support_ticket", resource_id=t.id,
            details={"number": number, "module": body.module, "priority": body.priority})
    db.commit()
    db.refresh(t)
    return _out(db, t)


def _visible(p: Principal, t: SupportTicket) -> None:
    if t.created_by != p.user.id and "tenant_settings:administer" not in p.permissions:
        raise NotFound("Ticket not found")


@router.get("/support/tickets")
def my_tickets(p: Principal = Depends(require()), db: Session = Depends(get_db, scope="function")) -> list[dict[str, Any]]:
    stmt = select(SupportTicket).where(SupportTicket.tenant_id == p.tenant_id)
    if "tenant_settings:administer" not in p.permissions:
        stmt = stmt.where(SupportTicket.created_by == p.user.id)
    return [_out(db, t) for t in db.scalars(stmt.order_by(SupportTicket.updated_at.desc()).limit(300))]


@router.get("/support/tickets/{ticket_id}")
def get_ticket(ticket_id: uuid.UUID, p: Principal = Depends(require()), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    t = get_owned(db, SupportTicket, p.tenant_id, ticket_id, label="Ticket")
    _visible(p, t)
    return _out(db, t, messages=True)


@router.post("/support/tickets/{ticket_id}/messages")
def reply(ticket_id: uuid.UUID, body: MessageIn, p: Principal = Depends(require()), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    t = get_owned(db, SupportTicket, p.tenant_id, ticket_id, label="Ticket")
    _visible(p, t)
    db.add(SupportMessage(tenant_id=t.tenant_id, ticket_id=t.id, author_id=p.user.id, from_support=False, body=body.body))
    if t.status in ("waiting", "resolved"):
        t.status = "open"
    t.updated_at = datetime.now(UTC)
    db.commit()
    db.refresh(t)
    return _out(db, t, messages=True)


@router.post("/support/tickets/{ticket_id}/close")
def close(ticket_id: uuid.UUID, p: Principal = Depends(require()), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    t = get_owned(db, SupportTicket, p.tenant_id, ticket_id, label="Ticket")
    _visible(p, t)
    t.status, t.closed_at = "closed", datetime.now(UTC)
    db.commit()
    return _out(db, t)


# ------------------------------------------------------------------ support team
SUPPORT = require_platform("platform:support")


def _platform(db: Session) -> Session:
    set_session_tenant(db, None, bypass_rls=True)
    return db


@router.get("/platform/support/tickets")
def support_queue(state: Literal["open", "closed", "all"] = "open", tenant_id: uuid.UUID | None = None,
                  _: Principal = Depends(SUPPORT), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    _platform(db)
    stmt = select(SupportTicket)
    if state == "open":
        stmt = stmt.where(SupportTicket.status.in_(OPEN))
    elif state == "closed":
        stmt = stmt.where(SupportTicket.status.notin_(OPEN))
    if tenant_id:
        stmt = stmt.where(SupportTicket.tenant_id == tenant_id)
    tenants = dict(db.execute(select(Tenant.id, Tenant.name)).all())
    counts = dict(db.execute(select(SupportTicket.status, func.count()).group_by(SupportTicket.status)).all())
    rows = db.scalars(stmt.order_by(SupportTicket.updated_at.desc()).limit(500))
    return {"counts": {"open": sum(v for k, v in counts.items() if k in OPEN),
                       "closed": sum(v for k, v in counts.items() if k not in OPEN)},
            "items": [_out(db, t, tenant_name=tenants.get(t.tenant_id)) for t in rows]}


def _ticket(db: Session, ticket_id: uuid.UUID) -> SupportTicket:
    t = db.get(SupportTicket, ticket_id)
    if t is None:
        raise NotFound("Ticket not found")
    return t


@router.get("/platform/support/tickets/{ticket_id}")
def support_ticket(ticket_id: uuid.UUID, _: Principal = Depends(SUPPORT), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    _platform(db)
    t = _ticket(db, ticket_id)
    tenant = db.get(Tenant, t.tenant_id)
    return _out(db, t, messages=True, tenant_name=tenant.name if tenant else None)


@router.post("/platform/support/tickets/{ticket_id}/messages")
def support_reply(ticket_id: uuid.UUID, body: MessageIn, p: Principal = Depends(SUPPORT),
                  db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    _platform(db)
    t = _ticket(db, ticket_id)
    db.add(SupportMessage(tenant_id=t.tenant_id, ticket_id=t.id, author_id=p.user.id, from_support=True, body=body.body))
    if t.status == "open":
        t.status = "in_progress"
    t.assigned_to = t.assigned_to or p.user.id
    t.updated_at = datetime.now(UTC)
    notify(db, t.tenant_id, [t.created_by], kind="support_reply", title=f"Réponse du support — ticket #{t.number}",
           body=body.body[:300], link="/support")
    db.flush()
    db.refresh(t)
    return _out(db, t, messages=True)


@router.put("/platform/support/tickets/{ticket_id}")
def support_update(ticket_id: uuid.UUID, body: TicketUpdate, p: Principal = Depends(SUPPORT),
                   db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    _platform(db)
    t = _ticket(db, ticket_id)
    if body.assigned_to and body.assigned_to not in _support_users(db):
        raise Forbidden("Tickets can only be assigned to support members", code="invalid_assignee")
    if body.status:
        t.status = body.status
        t.closed_at = datetime.now(UTC) if body.status in ("resolved", "closed") else None
        if body.status in ("resolved", "closed"):
            notify(db, t.tenant_id, [t.created_by], kind="support_reply",
                   title=f"Ticket #{t.number} {'résolu' if body.status == 'resolved' else 'fermé'}", link="/support")
    if body.priority:
        t.priority = body.priority
    if body.assigned_to:
        t.assigned_to = body.assigned_to
    t.updated_at = datetime.now(UTC)
    p.audit(db, "support.ticket_updated", tenant_id=t.tenant_id, resource_type="support_ticket", resource_id=t.id,
            details=body.model_dump(exclude_none=True, mode="json"))
    return _out(db, t)


@router.get("/platform/support/tenants/{tenant_id}/documents")
def support_tenant_documents(tenant_id: uuid.UUID, q: str | None = Query(default=None, max_length=100),
                             p: Principal = Depends(SUPPORT), db: Session = Depends(get_db, scope="function")) -> list[dict[str, Any]]:
    """Read-only list of a tenant's documents for investigation — only if that tenant enabled support. Audited."""
    _platform(db)
    if db.get(Tenant, tenant_id) is None:
        raise NotFound("Tenant not found")
    check_module(db, tenant_id, "support")
    stmt = select(Document).where(Document.tenant_id == tenant_id, Document.deleted_at.is_(None))
    if q:
        stmt = stmt.where(Document.title.ilike(f"%{q}%"))
    rows = db.scalars(stmt.order_by(Document.created_at.desc()).limit(200)).all()
    p.audit(db, "support.tenant_documents_viewed", tenant_id=tenant_id, resource_type="tenant", resource_id=tenant_id,
            details={"q": q, "count": len(rows)})
    return [{"id": str(d.id), "title": d.title, "status": d.status.value, "mime_type": d.mime_type,
             "document_type": d.document_type.name if d.document_type else None, "ocr_status": d.ocr_status.value,
             "ai_status": d.ai_status.value, "created_at": d.created_at} for d in rows]
