"""Auto-processing: the tenant option, each member's « autotraitement », the waiting list and processing on request."""
from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.errors import Forbidden
from app.database.session import get_db
from app.models import Document
from app.schemas.ged import DocumentOut
from app.security import doc_access
from app.security.context import Principal, require
from app.services import auto_processing as ap

router = APIRouter(prefix="/auto-processing", tags=["auto-processing"])


def _scope(db: Session) -> Any:
    sid = db.info.get("service_id")
    return Document.service_id.is_(None) if sid is None else or_(Document.service_id.is_(None), Document.service_id == sid)


def _held(db: Session, p: Principal, mine: bool = False) -> Any:
    q = ap.held_query(p.tenant_id).where(_scope(db), doc_access.condition(db))
    return q.where(Document.owner_id == p.user.id) if mine else q


def _count(db: Session, q: Any) -> int:
    return db.scalar(select(func.count()).select_from(q.subquery())) or 0


@router.get("/status")
def status(p: Principal = Depends(require("document:read")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    """What a member needs: is the option on, is my autotraitement on, how many documents wait."""
    cfg = ap.config(db, p.tenant_id)
    out: dict[str, Any] = {"enabled": cfg["enabled"], "hold_incoming": cfg["hold_incoming"],
                           "allow_user_toggle": cfg["allow_user_toggle"],
                           "my_auto": ap.user_enabled(db, p.tenant_id, p.user.id, cfg), "pending": 0, "pending_mine": 0}
    if cfg["enabled"]:
        out["pending"] = _count(db, _held(db, p))
        out["pending_mine"] = _count(db, _held(db, p, mine=True))
    return out


@router.get("/config")
def get_config(p: Principal = Depends(require("tenant_settings:administer")),
               db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    return {**ap.config(db, p.tenant_id), "pending": _count(db, ap.held_query(p.tenant_id))}


class ConfigIn(BaseModel):
    enabled: bool | None = None
    hold_incoming: bool | None = None
    ocr_at_intake: bool | None = None
    sources: list[str] | None = None
    delay_hours: int | None = Field(default=None, ge=1, le=720)
    allow_user_toggle: bool | None = None
    default_user_on: bool | None = None


@router.put("/config")
def put_config(body: ConfigIn, p: Principal = Depends(require("tenant_settings:administer")),
               db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    patch = body.model_dump(exclude_unset=True)
    cfg = ap.save_config(db, p.tenant_id, patch)
    p.audit(db, "auto_processing.configure", resource_type="tenant", resource_id=p.tenant_id, details=patch)
    return cfg


class MeIn(BaseModel):
    enabled: bool
    process_pending: bool = False  # also process my documents that are already waiting


@router.put("/me")
def put_me(body: MeIn, p: Principal = Depends(require("document:read")),
           db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    from app.workers.celery_app import enqueue_processing

    cfg = ap.config(db, p.tenant_id)
    if not cfg["enabled"] or not cfg["allow_user_toggle"]:
        raise Forbidden("Le traitement automatique personnel n'est pas autorisé dans cette organisation")
    ap.set_user_enabled(db, p.tenant_id, p.user.id, body.enabled)
    queued: list[uuid.UUID] = []
    if body.enabled and body.process_pending:
        for doc in db.scalars(_held(db, p, mine=True).limit(500)):
            if ap.release(db, doc, by=p.user.id, mode="auto"):
                queued.append(doc.id)
    p.audit(db, "auto_processing.user_toggle", resource_type="user", resource_id=p.user.id, details={"enabled": body.enabled, "released": len(queued)})
    db.commit()
    for did in queued:
        enqueue_processing(p.tenant_id, did)
    return {"my_auto": body.enabled, "released": len(queued)}


@router.get("/pending")
def pending(mine: bool = False, page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=200),
            p: Principal = Depends(require("document:read")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    q = _held(db, p, mine=mine)
    total = _count(db, q)
    docs = db.scalars(q.order_by(Document.created_at.desc()).offset((page - 1) * page_size).limit(page_size)).all()
    return {"items": [DocumentOut.model_validate(d).model_dump(mode="json") for d in docs], "total": total,
            "page": page, "page_size": page_size}


class ProcessIn(BaseModel):
    ids: list[uuid.UUID] = Field(default_factory=list, max_length=500)
    all_pending: bool = False  # every waiting document I can see
    mode: str = Field(default="auto", pattern="^(auto|manual)$")


@router.post("/process")
def process(body: ProcessIn, p: Principal = Depends(require("document:update")),
            db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    """Process waiting documents: classification into the right type, OCR, metadata extraction."""
    from app.workers.celery_app import enqueue_processing

    q = _held(db, p)
    if not body.all_pending:
        if not body.ids:
            return {"released": 0, "skipped": 0}
        q = q.where(Document.id.in_(body.ids))
    queued = [d.id for d in db.scalars(q.limit(500)) if ap.release(db, d, by=p.user.id, mode=body.mode)]
    p.audit(db, "auto_processing.process", resource_type="document", details={"count": len(queued), "mode": body.mode})
    db.commit()
    for did in queued:
        enqueue_processing(p.tenant_id, did, priority=True)
    return {"released": len(queued), "skipped": max(0, len(body.ids) - len(queued)) if not body.all_pending else 0}
