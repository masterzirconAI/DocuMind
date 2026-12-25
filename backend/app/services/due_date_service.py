"""Due dates per document type: from a date metadata field (échéance, fin de contrat…) or N days after arrival;
reminders N days before, an « en retard » tag and a notification when the date has passed. Rules are set by the
administrator (Administration → Échéances); a daily sweep sends the reminders once each."""
from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ValidationFailed
from app.models import (
    Document,
    DocumentMetadataValue,
    DocumentTag,
    DocumentType,
    MetadataDefinition,
    ProcessingJob,
    TenantSetting,
)
from app.models.ged import StepStatus

KEY = "due_dates.rules"
STEP = "due_reminders"
OVERDUE_TAG = "en-retard"


def rules(db: Session, tenant_id: uuid.UUID) -> dict[str, dict[str, Any]]:
    v = db.scalar(select(TenantSetting.value).where(TenantSetting.tenant_id == tenant_id, TenantSetting.key == KEY))
    return dict(v) if isinstance(v, dict) else {}


def save_rule(db: Session, tenant_id: uuid.UUID, type_id: uuid.UUID, rule: dict[str, Any] | None) -> dict[str, Any]:
    dtype = db.get(DocumentType, type_id)
    if dtype is None or dtype.tenant_id != tenant_id:
        raise ValidationFailed("Type documentaire inconnu")
    current = rules(db, tenant_id)
    if rule is None:
        current.pop(str(type_id), None)
    else:
        field = rule.get("field") or None
        if field and field not in {f.technical_name for f in dtype.fields if f.data_type.value in ("date", "datetime")}:
            raise ValidationFailed("Choisissez un champ de type date de ce type documentaire")
        offset = rule.get("offset_days")
        if not field and not offset:
            raise ValidationFailed("Indiquez un champ date ou un délai en jours après l'arrivée")
        current[str(type_id)] = {"field": field, "offset_days": int(offset) if offset else None,
                                 "remind_days": sorted({max(0, min(int(x), 365)) for x in (rule.get("remind_days") or [7, 1])}, reverse=True)[:5],
                                 "notify": rule.get("notify") if rule.get("notify") in ("owner", "none") else "owner",
                                 "tag_overdue": bool(rule.get("tag_overdue", True))}
    row = db.scalar(select(TenantSetting).where(TenantSetting.tenant_id == tenant_id, TenantSetting.key == KEY))
    if row is None:
        db.add(TenantSetting(tenant_id=tenant_id, key=KEY, value=current))
    else:
        row.value = current
    db.flush()
    return current


def due_date(db: Session, doc: Document, rule: dict[str, Any]) -> date | None:
    if rule.get("field"):
        v = db.scalar(select(DocumentMetadataValue.value).join(MetadataDefinition, MetadataDefinition.id == DocumentMetadataValue.definition_id)
                      .where(DocumentMetadataValue.document_id == doc.id, MetadataDefinition.technical_name == rule["field"]))
        try:
            return date.fromisoformat(str(v)[:10]) if v else None
        except ValueError:
            return None
    return (doc.created_at + timedelta(days=int(rule["offset_days"]))).date() if rule.get("offset_days") else None


def upcoming(db: Session, tenant_id: uuid.UUID, access: Any, days: int = 30, limit: int = 100) -> list[dict[str, Any]]:
    out = []
    today = date.today()
    for type_id, rule in rules(db, tenant_id).items():
        docs = db.scalars(select(Document).where(Document.tenant_id == tenant_id, Document.document_type_id == uuid.UUID(type_id),
                                                 Document.deleted_at.is_(None), access).limit(2000)).all()
        for d in docs:
            due = due_date(db, d, rule)
            if due and due <= today + timedelta(days=days):
                out.append({"document_id": str(d.id), "title": d.title, "type": d.document_type.name if d.document_type else None,
                            "due": due.isoformat(), "days_left": (due - today).days, "overdue": due < today})
    return sorted(out, key=lambda x: x["due"])[:limit]


def sweep() -> dict[str, int]:
    from app.database.session import session_scope
    from app.services.notification_service import notify

    sent = 0
    with session_scope(bypass_rls=True) as db:
        tenants = [t for t, v in db.execute(select(TenantSetting.tenant_id, TenantSetting.value).where(TenantSetting.key == KEY)) if v]
    today = date.today()
    for tid in tenants:
        with session_scope(tenant_id=tid) as db:
            for type_id, rule in rules(db, tid).items():
                for d in db.scalars(select(Document).where(Document.tenant_id == tid, Document.document_type_id == uuid.UUID(type_id),
                                                           Document.deleted_at.is_(None)).limit(5000)):
                    due = due_date(db, d, rule)
                    if due is None:
                        continue
                    left = (due - today).days
                    job = db.scalar(select(ProcessingJob).where(ProcessingJob.document_id == d.id, ProcessingJob.step == STEP,
                                                                ProcessingJob.version_number == 0))
                    done = set((job.result or {}).get("sent") or []) if job else set()
                    key = None
                    if left < 0:
                        key = f"overdue:{due.isoformat()}"
                    else:
                        applicable = [n for n in rule["remind_days"] if left <= n]  # only the closest reminder, sent once
                        key = f"J-{min(applicable)}:{due.isoformat()}" if applicable else None
                    if not key or key in done:
                        continue
                    if left < 0 and rule.get("tag_overdue") and OVERDUE_TAG not in {t.tag for t in d.tags}:
                        d.tags.append(DocumentTag(tenant_id=tid, tag=OVERDUE_TAG))
                    if rule.get("notify") == "owner" and d.owner_id:
                        title = (f"Échéance dépassée ({due.strftime('%d/%m/%Y')}) : {d.title}" if left < 0
                                 else f"Échéance dans {left} jour(s) ({due.strftime('%d/%m/%Y')}) : {d.title}")
                        notify(db, tid, [d.owner_id], kind="due_date", title=title, link=f"/documents/{d.id}")
                    if job is None:
                        job = ProcessingJob(tenant_id=tid, document_id=d.id, version_number=0, step=STEP, status=StepStatus.completed, attempts=1)
                        db.add(job)
                    job.result = {"sent": sorted(done | {key}), "at": datetime.now(UTC).isoformat()}
                    sent += 1
    return {"sent": sent}
