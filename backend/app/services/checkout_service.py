"""Check-out / check-in follow-up: documents kept extracted too long.

A document checked out (extracted, locked) for more than ``checkout.alert_hours`` (48 h by default, set by the
administrator) is "overdue". Its participants see it as an alert — in the list (built-in filter), on the home page and on
the document — and receive one notification per day while it stays locked:

* the creator (owner) of the document and the person holding the check-out;
* the people with an open workflow task on it, an open assignment on it, or an open discussion about it.
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Document

DEFAULT_HOURS = 48
SETTING = "checkout.alert_hours"


def alert_hours(db: Session, tenant_id: uuid.UUID) -> int:
    from app.services.ai_service import get_setting

    try:
        return max(1, min(720, int(get_setting(db, tenant_id, SETTING, DEFAULT_HOURS) or DEFAULT_HOURS)))
    except (TypeError, ValueError):
        return DEFAULT_HOURS


def set_alert_hours(db: Session, tenant_id: uuid.UUID, hours: int) -> int:
    from app.models import TenantSetting

    hours = max(1, min(720, int(hours)))
    row = db.scalar(select(TenantSetting).where(TenantSetting.tenant_id == tenant_id, TenantSetting.key == SETTING))
    if row is None:
        db.add(TenantSetting(tenant_id=tenant_id, key=SETTING, value=hours))
    else:
        row.value = hours
    db.flush()
    return hours


def cutoff(hours: int) -> datetime:
    return datetime.now(UTC) - timedelta(hours=hours)


def is_overdue(doc: Document, hours: int) -> bool:
    return bool(doc.checked_out_by and doc.checked_out_at and doc.checked_out_at <= cutoff(hours))


def participants(db: Session, doc: Document) -> set[uuid.UUID]:
    from app.models import Assignment, Discussion, TaskStatus, WorkflowInstance, WorkflowTask

    ids: set[uuid.UUID] = {u for u in (doc.owner_id, doc.checked_out_by) if u}
    ids |= set(db.scalars(select(WorkflowTask.assignee_id).join(WorkflowInstance, WorkflowInstance.id == WorkflowTask.instance_id)
                          .where(WorkflowTask.tenant_id == doc.tenant_id, WorkflowInstance.document_id == doc.id,
                                 WorkflowTask.status == TaskStatus.pending)))
    sid = str(doc.id)
    for a in db.scalars(select(Assignment).where(Assignment.tenant_id == doc.tenant_id, Assignment.status == "open",
                                                 Assignment.assignee_user_id.is_not(None))):
        if sid in (a.document_ids or []) or a.target_ref == sid:
            ids.add(a.assignee_user_id)
            if a.created_by:
                ids.add(a.created_by)
    for d in db.scalars(select(Discussion).where(Discussion.tenant_id == doc.tenant_id, Discussion.status == "open")):
        if sid in (d.document_ids or []) or d.target_ref == sid:
            ids |= {uuid.UUID(str(u)) for u in d.participants or []}
    return ids


def _overdue_docs(db: Session, tenant_id: uuid.UUID, hours: int, limit: int = 500) -> list[Document]:
    return list(db.scalars(select(Document).where(
        Document.tenant_id == tenant_id, Document.deleted_at.is_(None), Document.checked_out_by.is_not(None),
        Document.checked_out_at <= cutoff(hours)).order_by(Document.checked_out_at).limit(limit)))


def brief(db: Session, doc: Document, names: dict[uuid.UUID, str]) -> dict[str, Any]:
    since = doc.checked_out_at
    return {"id": str(doc.id), "title": doc.title, "checked_out_by": str(doc.checked_out_by) if doc.checked_out_by else None,
            "checked_out_by_name": names.get(doc.checked_out_by) if doc.checked_out_by else None,
            "checked_out_at": since.isoformat() if since else None,
            "hours": int((datetime.now(UTC) - since).total_seconds() // 3600) if since else 0,
            "owner_id": str(doc.owner_id) if doc.owner_id else None}


def summary(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID, access: Any = None) -> dict[str, Any]:
    """Counts for the built-in filters + the overdue documents the current user takes part in (alerts)."""
    from sqlalchemy import func

    from app.services.document_service import user_names

    hours = alert_hours(db, tenant_id)
    base = select(func.count()).select_from(Document).where(
        Document.tenant_id == tenant_id, Document.deleted_at.is_(None), Document.checked_out_by.is_not(None))
    if access is not None:
        base = base.where(access)
    over = base.where(Document.checked_out_at <= cutoff(hours))
    alerts = [d for d in _overdue_docs(db, tenant_id, hours) if user_id in participants(db, d)]
    names = user_names(db, [d.checked_out_by for d in alerts])
    return {"alert_hours": hours, "total": db.scalar(base) or 0, "overdue": db.scalar(over) or 0,
            "mine": db.scalar(base.where(Document.checked_out_by == user_id)) or 0,
            "alerts": [brief(db, d, names) for d in alerts[:50]], "alerts_count": len(alerts)}


def sweep() -> dict[str, int]:
    """Hourly: notify the participants of each overdue check-out, at most once a day per document and person."""
    from app.database.session import session_scope
    from app.models import Notification, Tenant, TenantStatus
    from app.services.notification_service import notify

    sent = 0
    with session_scope(bypass_rls=True) as db:
        tenants = [t.id for t in db.scalars(select(Tenant).where(Tenant.status == TenantStatus.active))]
    for tid in tenants:
        with session_scope(tenant_id=tid) as db:
            hours = alert_hours(db, tid)
            day_ago = datetime.now(UTC) - timedelta(hours=24)
            for doc in _overdue_docs(db, tid, hours):
                recent = {r for r in db.scalars(select(Notification.user_id).where(
                    Notification.tenant_id == tid, Notification.kind == "checkout_overdue",
                    Notification.created_at >= day_ago, Notification.data["document_id"].astext == str(doc.id)))}
                who = [u for u in participants(db, doc) if u not in recent]
                if not who:
                    continue
                from app.services.document_service import user_names

                holder = user_names(db, [doc.checked_out_by]).get(doc.checked_out_by, "un utilisateur")
                age = int((datetime.now(UTC) - doc.checked_out_at).total_seconds() // 3600)
                sent += notify(db, tid, who, kind="checkout_overdue",
                               title=f"Document extrait depuis {age} h : {doc.title}"[:300],
                               body=f"« {doc.title} » est extrait (check-out) par {holder} depuis {age} heures "
                                    f"(alerte au-delà de {hours} h). Il reste verrouillé tant qu'il n'est pas réintégré (check-in).",
                               link=f"/documents/{doc.id}", data={"document_id": str(doc.id),
                                                                  "checked_out_at": doc.checked_out_at.isoformat()})
    return {"notified": sent}
