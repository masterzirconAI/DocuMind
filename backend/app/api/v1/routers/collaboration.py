"""Document collaboration (notes, discussions, history, ownership) and the events & logs console (tenant + Pilot)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.errors import Forbidden, ValidationFailed
from app.database.session import get_db, set_session_tenant
from app.models import (
    AuditLog,
    ConnectorItem,
    Document,
    DocumentComment,
    EventRuleRun,
    ExternalShareAccess,
    Notification,
    ProcessingJob,
    Tenant,
    User,
    UserTenant,
    WebhookDelivery,
)
from app.repositories.base import get_owned
from app.schemas.common import Message
from app.security.context import Principal, require, require_platform
from app.services.notification_service import notify

router = APIRouter(tags=["Collaboration & logs"])


# ------------------------------------------------------------------ notes & discussions
class CommentIn(BaseModel):
    body: str = Field(min_length=1, max_length=10_000)
    kind: Literal["note", "discussion"] = "discussion"
    private: bool = False
    parent_id: uuid.UUID | None = None
    page: int | None = Field(default=None, ge=1)
    mentions: list[uuid.UUID] = Field(default_factory=list, max_length=20)
    # sticky note laid over the page: colour + position (fractions of the page). The file is never modified.
    color: Literal["red", "yellow", "white"] | None = None
    pos_x: float | None = Field(default=None, ge=0, le=1)
    pos_y: float | None = Field(default=None, ge=0, le=1)


class StickyMoveIn(BaseModel):
    body: str | None = Field(default=None, min_length=1, max_length=10_000)
    color: Literal["red", "yellow", "white"] | None = None
    pos_x: float | None = Field(default=None, ge=0, le=1)
    pos_y: float | None = Field(default=None, ge=0, le=1)
    page: int | None = Field(default=None, ge=1)


def _comment_out(c: DocumentComment, names: dict[uuid.UUID, str], me: uuid.UUID) -> dict[str, Any]:
    return {"id": str(c.id), "kind": c.kind, "private": c.private, "parent_id": str(c.parent_id) if c.parent_id else None,
            "body": c.body, "page": c.page, "author_name": names.get(c.author_id), "mine": c.author_id == me,
            "created_at": c.created_at, "color": c.color, "pos_x": c.pos_x, "pos_y": c.pos_y}


@router.get("/documents/{document_id}/comments")
def comments(document_id: uuid.UUID, p: Principal = Depends(require("document:read")), db: Session = Depends(get_db, scope="function")) -> list[dict[str, Any]]:
    doc = get_owned(db, Document, p.tenant_id, document_id, include_deleted=True, label="Document")
    rows = db.scalars(select(DocumentComment).where(DocumentComment.document_id == doc.id)
                      .order_by(DocumentComment.created_at)).all()
    rows = [c for c in rows if not c.private or c.author_id == p.user.id]
    names = dict(db.execute(select(User.id, User.full_name).where(User.id.in_({c.author_id for c in rows}))).all()) if rows else {}
    return [_comment_out(c, names, p.user.id) for c in rows]


@router.post("/documents/{document_id}/comments", status_code=201)
def add_comment(document_id: uuid.UUID, body: CommentIn, p: Principal = Depends(require("document:read")),
                db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    doc = get_owned(db, Document, p.tenant_id, document_id, label="Document")
    if body.color:
        if "document:update" not in p.permissions:
            raise Forbidden("Poser une note colorée sur un document demande le droit de modifier ce document", code="annotate_denied")
        body.kind = "note"
        body.page = body.page or 1
        body.pos_x = 0.08 if body.pos_x is None else body.pos_x
        body.pos_y = 0.08 if body.pos_y is None else body.pos_y
    if body.parent_id:
        parent = get_owned(db, DocumentComment, p.tenant_id, body.parent_id, label="Comment")
        if parent.document_id != doc.id:
            raise ValidationFailed("The reply must belong to the same document")
    mentions = set(db.scalars(select(UserTenant.user_id).where(UserTenant.tenant_id == p.tenant_id,
                                                               UserTenant.user_id.in_(body.mentions)))) if body.mentions else set()
    c = DocumentComment(tenant_id=p.tenant_id, document_id=doc.id, author_id=p.user.id, kind=body.kind,
                        private=body.private and body.kind == "note", parent_id=body.parent_id, body=body.body,
                        page=body.page, mentions=[str(m) for m in mentions], color=body.color,
                        pos_x=body.pos_x if body.color else None, pos_y=body.pos_y if body.color else None)
    db.add(c)
    db.flush()
    if mentions and not c.private:
        notify(db, p.tenant_id, [m for m in mentions if m != p.user.id], kind="mention",
               title=f"{p.user.full_name} vous mentionne sur « {doc.title} »", body=body.body[:300],
               link=f"/documents/{doc.id}")
    p.audit(db, f"document.{body.kind}_added", resource_type="document", resource_id=doc.id,
            details={"private": c.private, "mentions": len(mentions), "color": c.color, "page": c.page})
    db.commit()
    return _comment_out(c, {p.user.id: p.user.full_name}, p.user.id)


@router.patch("/documents/{document_id}/comments/{comment_id}")
def move_sticky(document_id: uuid.UUID, comment_id: uuid.UUID, body: StickyMoveIn, p: Principal = Depends(require("document:read")),
                db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    """Move, recolour or edit a sticky note (its author only)."""
    c = get_owned(db, DocumentComment, p.tenant_id, comment_id, label="Comment")
    if c.document_id != document_id or not c.color:
        raise ValidationFailed("Seules les notes colorées se déplacent")
    if c.author_id != p.user.id:
        raise Forbidden("Seul l'auteur peut modifier cette note")
    for k, v in body.model_dump(exclude_none=True).items():
        setattr(c, k, v)
    db.commit()
    return _comment_out(c, {p.user.id: p.user.full_name}, p.user.id)


@router.delete("/documents/{document_id}/comments/{comment_id}", response_model=Message)
def delete_comment(document_id: uuid.UUID, comment_id: uuid.UUID, p: Principal = Depends(require("document:read")),
                   db: Session = Depends(get_db, scope="function")) -> Message:
    c = get_owned(db, DocumentComment, p.tenant_id, comment_id, label="Comment")
    if c.author_id != p.user.id and "tenant_settings:administer" not in p.permissions:
        raise Forbidden("Only the author or an administrator can delete this comment")
    db.delete(c)
    db.commit()
    return Message(message="Comment deleted")


# GET /documents/{id}/history: see routers/assignments.py (business and technical history)


class OwnerIn(BaseModel):
    user_id: uuid.UUID


@router.put("/documents/{document_id}/owner")
def change_owner(document_id: uuid.UUID, body: OwnerIn, p: Principal = Depends(require("document:update", "user:read")),
                 db: Session = Depends(get_db, scope="function")) -> dict[str, str]:
    doc = get_owned(db, Document, p.tenant_id, document_id, label="Document")
    if not db.scalar(select(UserTenant.id).where(UserTenant.tenant_id == p.tenant_id, UserTenant.user_id == body.user_id)):
        raise ValidationFailed("The new owner must be a member of the organisation")
    old = doc.owner_id
    doc.owner_id = body.user_id
    p.audit(db, "document.owner_changed", resource_type="document", resource_id=doc.id,
            details={"from": str(old) if old else None, "to": str(body.user_id)})
    db.commit()
    return {"owner_id": str(body.user_id)}


# ------------------------------------------------------------------ events & logs
SOURCES = {
    "audit": "Journal d'audit (immuable)",
    "pipeline": "Traitements (pipeline)",
    "rules": "Gestionnaires d'événements",
    "webhooks": "Webhooks",
    "connectors": "Connecteurs",
    "shares": "Accès aux partages externes",
    "notifications": "Notifications",
}
PURGEABLE = {"pipeline", "rules", "webhooks", "connectors", "shares", "notifications"}


def _rows(db: Session, source: str, tenant_id: uuid.UUID | None, frm: datetime | None, to: datetime | None,
          q: str | None, limit: int) -> list[dict[str, Any]]:
    def window(col, stmt):  # type: ignore[no-untyped-def]
        if frm:
            stmt = stmt.where(col >= frm)
        if to:
            stmt = stmt.where(col <= to)
        return stmt

    if source == "audit":
        stmt = select(AuditLog)
        if tenant_id:
            stmt = stmt.where(AuditLog.tenant_id == tenant_id)
        if q:
            stmt = stmt.where(AuditLog.action.ilike(f"%{q}%") | AuditLog.actor_email.ilike(f"%{q}%"))
        rows = db.scalars(window(AuditLog.created_at, stmt).order_by(AuditLog.id.desc()).limit(limit))
        return [{"tenant_id": str(a.tenant_id) if a.tenant_id else None, "at": a.created_at, "type": a.action,
                 "status": a.outcome, "actor": a.actor_email, "target": f"{a.resource_type or ''} {a.resource_id or ''}".strip(),
                 "details": a.details} for a in rows]
    model, at, fmt = {
        "pipeline": (ProcessingJob, ProcessingJob.updated_at,
                     lambda r: {"type": r.step, "status": r.status.value, "target": f"document {r.document_id}",
                                "details": {"attempts": r.attempts, "error": (r.error or "")[:300], "result": r.result}}),
        "rules": (EventRuleRun, EventRuleRun.created_at,
                  lambda r: {"type": r.event, "status": r.status, "target": f"document {r.document_id}", "details": r.detail}),
        "webhooks": (WebhookDelivery, WebhookDelivery.created_at,
                     lambda r: {"type": r.event, "status": r.status, "target": str(r.endpoint_id),
                                "details": {"attempts": r.attempts, "http": r.response_status, "error": r.error}}),
        "connectors": (ConnectorItem, ConnectorItem.created_at,
                       lambda r: {"type": "import", "status": r.status, "target": r.name, "details": {"detail": r.detail}}),
        "shares": (ExternalShareAccess, ExternalShareAccess.created_at,
                   lambda r: {"type": r.action, "status": "ok", "target": f"partage {r.share_id}",
                              "details": {"ip": r.ip_address, "document": str(r.document_id) if r.document_id else None}}),
        "notifications": (Notification, Notification.created_at,
                          lambda r: {"type": r.kind, "status": "lu" if r.is_read else "non lu", "target": r.title, "details": {}}),
    }[source]
    stmt = select(model)
    if tenant_id:
        stmt = stmt.where(model.tenant_id == tenant_id)
    rows = db.scalars(window(at, stmt).order_by(at.desc()).limit(limit))
    return [{"tenant_id": str(r.tenant_id), "at": getattr(r, "updated_at", None) or r.created_at, "actor": None, **fmt(r)}
            for r in rows]


def _purge(db: Session, source: str, tenant_id: uuid.UUID | None, before: datetime) -> int:
    if source not in PURGEABLE:
        raise ValidationFailed("The audit trail is tamper-evident and cannot be purged", code="audit_immutable")
    model, at = {"pipeline": (ProcessingJob, ProcessingJob.updated_at), "rules": (EventRuleRun, EventRuleRun.created_at),
                 "webhooks": (WebhookDelivery, WebhookDelivery.created_at), "connectors": (ConnectorItem, ConnectorItem.created_at),
                 "shares": (ExternalShareAccess, ExternalShareAccess.created_at),
                 "notifications": (Notification, Notification.created_at)}[source]
    stmt = delete(model).where(at < before)
    if tenant_id:
        stmt = stmt.where(model.tenant_id == tenant_id)
    if source == "pipeline":  # keep the state of documents still in progress
        stmt = stmt.where(ProcessingJob.status.notin_(["pending", "running"]))
    return db.execute(stmt).rowcount or 0


@router.get("/logs/sources")
def log_sources(_: Principal = Depends(require("audit:read"))) -> dict[str, Any]:
    return {"sources": SOURCES, "purgeable": sorted(PURGEABLE)}


@router.get("/logs")
def tenant_logs(source: str = "audit", frm: datetime | None = Query(default=None, alias="from"), to: datetime | None = None,
                q: str | None = Query(default=None, max_length=100), limit: int = Query(200, ge=1, le=1000),
                p: Principal = Depends(require("audit:read")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    if source not in SOURCES:
        raise ValidationFailed("Unknown source")
    return {"source": source, "items": _rows(db, source, p.tenant_id, frm, to, q, limit)}


@router.delete("/logs/{source}")
def tenant_purge(source: str, before: datetime, p: Principal = Depends(require("tenant_settings:administer")),
                 db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    n = _purge(db, source, p.tenant_id, before)
    p.audit(db, "logs.purged", resource_type="logs", resource_id=source, details={"before": before.isoformat(), "deleted": n})
    db.commit()
    return {"deleted": n}


@router.get("/platform/logs")
def platform_logs(source: str = "audit", tenant_id: uuid.UUID | None = None,
                  frm: datetime | None = Query(default=None, alias="from"), to: datetime | None = None,
                  q: str | None = Query(default=None, max_length=100), limit: int = Query(300, ge=1, le=2000),
                  _: Principal = Depends(require_platform("platform:read")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    set_session_tenant(db, None, bypass_rls=True)
    if source not in SOURCES:
        raise ValidationFailed("Unknown source")
    items = _rows(db, source, tenant_id, frm, to, q, limit)
    tenants = dict(db.execute(select(Tenant.id, Tenant.name)).all())
    for i in items:
        i["tenant"] = tenants.get(uuid.UUID(i["tenant_id"])) if i.get("tenant_id") else "Plateforme"
    by_tenant: dict[str, int] = {}
    for i in items:
        by_tenant[i["tenant"] or "—"] = by_tenant.get(i["tenant"] or "—", 0) + 1
    return {"source": source, "items": items, "by_tenant": by_tenant}


@router.delete("/platform/logs/{source}")
def platform_purge(source: str, before: datetime, tenant_id: uuid.UUID | None = None,
                   p: Principal = Depends(require_platform("platform:administer")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    set_session_tenant(db, None, bypass_rls=True)
    n = _purge(db, source, tenant_id, before)
    p.audit(db, "platform.logs_purged", tenant_id=None, resource_type="logs", resource_id=source,
            details={"tenant_id": str(tenant_id) if tenant_id else "all", "before": before.isoformat(), "deleted": n})
    return {"deleted": n}

