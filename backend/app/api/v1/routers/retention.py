"""Records management: legal hold on documents and the disposition queue (documents at the end of their retention)."""

from __future__ import annotations

import uuid
from typing import Any, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.database.session import get_db
from app.models import Document
from app.repositories.base import get_owned
from app.security.context import Principal, require
from app.services import retention_service
from app.storage.providers import get_storage

router = APIRouter(tags=["Records management"])
log = get_logger(__name__)
ADMIN = require("tenant_settings:administer")


class HoldIn(BaseModel):
    reason: str = Field(min_length=3, max_length=2000)


class DecisionIn(BaseModel):
    document_ids: list[uuid.UUID] = Field(min_length=1, max_length=200)
    decision: Literal["destroy", "extend", "keep", "archive"]
    extend_months: int | None = Field(default=None, ge=1, le=600)
    comment: str | None = Field(default=None, max_length=1000)


@router.post("/documents/{document_id}/legal-hold")
def hold(document_id: uuid.UUID, body: HoldIn, p: Principal = Depends(ADMIN), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    doc = get_owned(db, Document, p.tenant_id, document_id, include_deleted=True, label="Document")
    retention_service.set_hold(db, doc, reason=body.reason, user_id=p.user.id)
    p.audit(db, "document.legal_hold_set", resource_type="document", resource_id=doc.id, details={"reason": doc.legal_hold_reason})
    db.commit()
    return {"legal_hold": True, "reason": doc.legal_hold_reason}


@router.delete("/documents/{document_id}/legal-hold")
def lift(document_id: uuid.UUID, p: Principal = Depends(ADMIN), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    doc = get_owned(db, Document, p.tenant_id, document_id, include_deleted=True, label="Document")
    retention_service.lift_hold(db, doc)
    p.audit(db, "document.legal_hold_lifted", resource_type="document", resource_id=doc.id)
    db.commit()
    return {"legal_hold": False}


@router.get("/retention/queue")
def disposition_queue(p: Principal = Depends(ADMIN), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    docs = retention_service.queue(db, p.tenant_id)
    return {"actions": retention_service.ACTIONS, "items": [
        {"id": str(d.id), "title": d.title, "document_type": d.document_type.name if d.document_type else None,
         "retention_until": d.retention_until, "retention_status": d.retention_status, "legal_hold": d.legal_hold,
         "created_at": d.created_at} for d in docs]}


@router.post("/retention/decide")
def decide(body: DecisionIn, p: Principal = Depends(ADMIN), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    done, skipped, files = 0, [], []
    for doc_id in dict.fromkeys(body.document_ids):
        doc = get_owned(db, Document, p.tenant_id, doc_id, label="Document")
        if doc.legal_hold:
            skipped.append({"id": str(doc.id), "reason": "legal_hold"})
            continue
        provider, title = doc.storage_provider, doc.title
        files += [(provider, k) for k in retention_service.decide(db, p.tenant_id, doc, body.decision, body.extend_months)]
        p.audit(db, f"retention.{body.decision}", resource_type="document", resource_id=doc_id,
                details={"title": title, "extend_months": body.extend_months, "comment": body.comment})
        done += 1
    db.commit()
    for provider, key in files:
        try:
            get_storage(provider).delete(key)
        except Exception:  # noqa: BLE001 — orphan object, reconciled later
            log.warning("retention_object_delete_failed", extra={"key": key})
    return {"done": done, "skipped": skipped}


# ------------------------------------------------------------------ due dates (échéances)
@router.get("/due-dates/rules")
def due_rules(p: Principal = Depends(require("document:read")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    from app.services import due_date_service

    return due_date_service.rules(db, p.tenant_id)


class DueRuleIn(BaseModel):
    field: str | None = Field(default=None, max_length=80)
    offset_days: int | None = Field(default=None, ge=1, le=3650)
    remind_days: list[int] = Field(default_factory=lambda: [7, 1], max_length=5)
    notify: str = Field(default="owner", pattern="^(owner|none)$")
    tag_overdue: bool = True


@router.put("/due-dates/rules/{type_id}")
def put_due_rule(type_id: uuid.UUID, body: DueRuleIn | None = None, p: Principal = Depends(require("tenant_settings:administer")),
                 db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    from app.services import due_date_service

    out = due_date_service.save_rule(db, p.tenant_id, type_id, body.model_dump() if body else None)
    p.audit(db, "due_dates.configure", resource_type="document_type", resource_id=type_id, details=body.model_dump() if body else {"removed": True})
    db.commit()
    return out


@router.delete("/due-dates/rules/{type_id}")
def delete_due_rule(type_id: uuid.UUID, p: Principal = Depends(require("tenant_settings:administer")),
                    db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    from app.services import due_date_service

    out = due_date_service.save_rule(db, p.tenant_id, type_id, None)
    db.commit()
    return out


@router.get("/due-dates/upcoming")
def upcoming_due(days: int = 30, p: Principal = Depends(require("document:read")), db: Session = Depends(get_db, scope="function")) -> list[dict[str, Any]]:
    from app.security import doc_access
    from app.services import due_date_service

    return due_date_service.upcoming(db, p.tenant_id, doc_access.condition(db), days=max(1, min(days, 365)))
