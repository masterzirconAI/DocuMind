"""Records management: retention periods per document type, disposition at term, legal hold.

Principles
- The retention date is computed from the type's rule (from the creation date or from a date metadata).
- At term, nothing is destroyed silently: « review » and « destroy » put the document in the administrators'
  disposition queue; destruction only happens after an explicit decision, and is audited. « archive » archives it.
- A legal hold freezes the document: no trash, no destruction, no purge, no disposition, until it is lifted.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import Conflict, ValidationFailed
from app.models import Document, DocumentMetadataValue, DocumentStatus, DocumentType, MetadataDefinition

ACTIONS = {"review": "Revue", "archive": "Archivage automatique", "destroy": "Destruction (après validation)"}


def validate_rule(rule: dict[str, Any] | None) -> dict[str, Any] | None:
    if not rule:
        return None
    years, months = int(rule.get("years") or 0), int(rule.get("months") or 0)
    if years < 0 or months < 0 or years > 200 or (years == 0 and months == 0):
        raise ValidationFailed("Retention needs a positive duration", code="invalid_retention")
    start = str(rule.get("from") or "created")
    if start != "created" and not (start.startswith("metadata:") and len(start) > 9):
        raise ValidationFailed("Retention start must be 'created' or 'metadata:<field>'", code="invalid_retention")
    action = rule.get("action") or "review"
    if action not in ACTIONS:
        raise ValidationFailed("Unknown retention action", code="invalid_retention")
    return {"years": years, "months": months, "from": start, "action": action}


def _add(d: date, years: int, months: int) -> date:
    import calendar

    m = d.month - 1 + months
    y, m = d.year + years + m // 12, m % 12 + 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def _start_date(db: Session, doc: Document, start: str) -> date | None:
    if start == "created":
        return doc.created_at.date()
    field = start.split(":", 1)[1]
    raw = db.scalar(select(DocumentMetadataValue.value).join(MetadataDefinition, MetadataDefinition.id == DocumentMetadataValue.definition_id)
                    .where(DocumentMetadataValue.document_id == doc.id, MetadataDefinition.technical_name == field))
    if not raw:
        return None
    try:
        return date.fromisoformat(str(raw)[:10])
    except ValueError:
        return None


def compute(db: Session, doc: Document) -> date | None:
    """(Re)computes the retention date from the document type's rule. Kept unchanged for extended documents."""
    if doc.retention_status == "extended":
        return doc.retention_until
    rule = doc.document_type.retention_rule if doc.document_type_id and doc.document_type else None
    if not rule:
        doc.retention_until = None
        return None
    start = _start_date(db, doc, rule.get("from") or "created")
    doc.retention_until = _add(start, rule.get("years", 0), rule.get("months", 0)) if start else None
    return doc.retention_until


def assert_not_held(doc: Document, action: str = "delete") -> None:
    if doc.legal_hold:
        raise Conflict(f"This document is under legal hold and cannot be {action}d", code="legal_hold")


def set_hold(db: Session, doc: Document, *, reason: str, user_id: uuid.UUID) -> None:
    if len((reason or "").strip()) < 3:
        raise ValidationFailed("A reason is required for a legal hold", code="reason_required")
    doc.legal_hold, doc.legal_hold_reason = True, reason.strip()[:2000]
    doc.legal_hold_by, doc.legal_hold_at = user_id, datetime.now(UTC)
    db.flush()


def lift_hold(db: Session, doc: Document) -> None:
    doc.legal_hold, doc.legal_hold_reason, doc.legal_hold_by, doc.legal_hold_at = False, None, None, None
    db.flush()


def sweep(today: date | None = None) -> dict[str, int]:
    """Daily job: compute missing dates, then apply the action of every document reaching its term."""
    from app.database.session import session_scope
    from app.models import Role, UserRole
    from app.services import audit_service
    from app.services.notification_service import notify

    today = today or date.today()
    out = {"computed": 0, "due": 0, "archived": 0, "pending_destruction": 0}
    with session_scope(bypass_rls=True) as db:
        typed = select(DocumentType.id).where(DocumentType.retention_rule.is_not(None))
        for doc in db.scalars(select(Document).where(Document.retention_until.is_(None), Document.deleted_at.is_(None),
                                                     Document.document_type_id.in_(typed)).limit(5000)):
            if compute(db, doc):
                out["computed"] += 1
        due = db.scalars(select(Document).where(Document.retention_until.is_not(None), Document.retention_until <= today,
                                                Document.deleted_at.is_(None), Document.legal_hold.is_(False),
                                                Document.retention_status.is_(None)).limit(5000)).all()
        per_tenant: dict[uuid.UUID, int] = {}
        for doc in due:
            action = (doc.document_type.retention_rule or {}).get("action", "review") if doc.document_type else "review"
            if action == "archive":
                doc.status, doc.retention_status = DocumentStatus.archived, "archived"
                out["archived"] += 1
            elif action == "destroy":
                doc.retention_status = "pending_destruction"
                out["pending_destruction"] += 1
            else:
                doc.retention_status = "due"
                out["due"] += 1
            audit_service.record(db, action="retention.term_reached", tenant_id=doc.tenant_id, resource_type="document",
                                 resource_id=doc.id, details={"action": action, "retention_until": doc.retention_until.isoformat()})
            if action != "archive":
                per_tenant[doc.tenant_id] = per_tenant.get(doc.tenant_id, 0) + 1
        for tenant_id, n in per_tenant.items():
            admins = list(db.scalars(select(UserRole.user_id).join(Role, Role.id == UserRole.role_id)
                                     .where(UserRole.tenant_id == tenant_id, Role.code == "tenant_admin")))
            notify(db, tenant_id, admins, kind="retention", title=f"{n} document(s) arrivé(s) en fin de conservation",
                   body="Décidez de leur sort dans Administration › Conservation.", link="/admin/retention")
    return out


def queue(db: Session, tenant_id: uuid.UUID) -> list[Document]:
    return list(db.scalars(select(Document).where(Document.tenant_id == tenant_id, Document.deleted_at.is_(None),
                                                  Document.retention_status.in_(["due", "pending_destruction"]))
                           .order_by(Document.retention_until).limit(1000)))


def decide(db: Session, tenant_id: uuid.UUID, doc: Document, decision: str, extend_months: int | None) -> list[str]:
    """destroy → permanent deletion (returns storage keys) · extend → new term · keep → no further term · archive."""
    from app.services.document_service import purge

    assert_not_held(doc, "destroy" if decision == "destroy" else "change")
    if decision == "destroy":
        doc.deleted_at = datetime.now(UTC)
        db.flush()
        return purge(db, tenant_id, doc.id)
    if decision == "extend":
        if not extend_months or extend_months < 1:
            raise ValidationFailed("Give the extension in months", code="invalid_extension")
        doc.retention_until = _add(max(doc.retention_until or date.today(), date.today()), 0, extend_months)
        doc.retention_status = "extended"
    elif decision == "keep":
        doc.retention_until, doc.retention_status = None, "extended"
    elif decision == "archive":
        doc.status, doc.retention_status = DocumentStatus.archived, "archived"
    else:
        raise ValidationFailed("Unknown decision", code="invalid_decision")
    db.flush()
    return []
