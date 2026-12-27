"""Assignments (document / binder → person or AI, for validation, review or information) and business / technical history."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.errors import NotFound
from app.database.session import get_db
from app.models import Assignment, BusinessObject, Document
from app.repositories.base import get_owned
from app.security.context import Principal, require
from app.services import assignment_service as svc
from app.services import history_service

router = APIRouter(tags=["Assignments & history"])


class AssignIn(BaseModel):
    purpose: str = Field(pattern="^(validation|review|information)$")
    target_type: str = Field(default="document", pattern="^(document|binder)$")
    target_ref: str = Field(min_length=1, max_length=4000)  # document id(s) comma-separated, or binder key
    assignee_kind: str = Field(pattern="^(human|ai|external)$")
    assignee_user_id: uuid.UUID | None = None
    assignee_agent: str | None = Field(default=None, max_length=60)
    instructions: str | None = Field(default=None, max_length=4000)
    due_at: datetime | None = None
    preset: str | None = Field(default=None, max_length=120)
    # external person (no platform account)
    external_email: str | None = Field(default=None, max_length=254)
    external_name: str | None = Field(default=None, max_length=200)
    expires_in_days: int = Field(default=14, ge=1, le=90)
    approve_transition: str | None = Field(default=None, max_length=60)
    reject_transition: str | None = Field(default=None, max_length=60)


@router.post("/assignments", status_code=201)
def create(body: AssignIn, p: Principal = Depends(require("document:read")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    data = body.model_dump()
    a = svc.create(db, p, data)
    external_link = None
    if a.assignee_kind == "external":
        from app.models import Tenant
        from app.services import external_assignment

        org = db.get(Tenant, p.tenant_id)
        sent = external_assignment.send_invitation(a, data["_token"], p.user.full_name or p.user.email, org.name if org else None)
        external_link = None if sent else external_assignment.link(data["_token"])  # no SMTP: the sender passes the link on
    p.audit(db, "assignment.created", resource_type="assignment", resource_id=a.id,
            details={"purpose": a.purpose, "assignee_kind": a.assignee_kind, "document_id": a.document_ids[0] if len(a.document_ids) == 1 else None,
                     "documents": len(a.document_ids)})
    if a.assignee_kind == "ai":
        svc.run_ai(db, p, a)
        for did in a.document_ids:
            p.audit(db, "assignment.ai_done", resource_type="document", resource_id=did,
                    details={"assignment": str(a.id), "status": a.status, "recommendation": (a.ai_result or {}).get("recommendation")})
    db.commit()
    return {**svc.out(db, a), "external_link": external_link}


@router.get("/assignments")
def listing(box: str = "all", document_id: uuid.UUID | None = None, p: Principal = Depends(require("document:read")),
            db: Session = Depends(get_db, scope="function")) -> list[dict[str, Any]]:
    return [svc.out(db, a) for a in svc.listing(db, p, box, document_id)]


class DecisionIn(BaseModel):
    decision: str = Field(pattern="^(approved|rejected|commented|acknowledged)$")
    comment: str | None = Field(default=None, max_length=4000)


@router.post("/assignments/{assignment_id}/decision")
def decide(assignment_id: uuid.UUID, body: DecisionIn, p: Principal = Depends(require("document:read")),
           db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    a = get_owned(db, Assignment, p.tenant_id, assignment_id, label="Assignment")
    svc.decide(db, p, a, body.decision, body.comment)
    for did in a.document_ids:
        p.audit(db, "assignment.decided", resource_type="document", resource_id=did,
                details={"assignment": str(a.id), "decision": a.decision, "comment": (a.comment or "")[:300]})
    if a.created_by and a.created_by != p.user.id:
        try:
            from app.services import notification_service

            notification_service.notify(db, p.tenant_id, [a.created_by], kind="assignment",
                                        title=f"{svc.PURPOSES[a.purpose]} : {a.decision} par {p.user.full_name}", body=a.comment or "",
                                        link=f"/documents/{a.document_ids[0]}" if a.document_ids else None)
        except Exception:  # noqa: BLE001, S110 - never block the answer
            pass
    db.commit()
    return svc.out(db, a)


@router.get("/assignments/presets")
def presets(p: Principal = Depends(require("document:read")), db: Session = Depends(get_db, scope="function")) -> list[dict[str, Any]]:
    return svc.presets(db, p)


class PresetIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    purpose: str = Field(pattern="^(validation|review|information)$")
    assignee_kind: str = Field(pattern="^(human|ai)$")
    assignee_user_id: str | None = None
    assignee_agent: str | None = None
    instructions: str | None = Field(default=None, max_length=2000)
    scope: str = Field(default="user", pattern="^(user|organisation)$")


@router.post("/assignments/presets", status_code=201)
def save_preset(body: PresetIn, p: Principal = Depends(require("document:read")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    out = svc.save_preset(db, p, body.model_dump())
    db.commit()
    return out


@router.delete("/assignments/presets/{preset_id}", status_code=204)
def delete_preset(preset_id: str, p: Principal = Depends(require("document:read")), db: Session = Depends(get_db, scope="function")) -> None:
    svc.delete_preset(db, p, preset_id)
    db.commit()


# ------------------------------------------------------------------ history
@router.get("/documents/{document_id}/history")
def document_history(document_id: uuid.UUID, kind: str = "business", p: Principal = Depends(require("document:read")),
                     db: Session = Depends(get_db, scope="function")) -> list[dict[str, Any]]:
    get_owned(db, Document, p.tenant_id, document_id, include_deleted=True, label="Document")
    if kind == "technical" and not (p.can("audit:read") or p.can("processing:read") or p.can("tenant_settings:administer")):
        raise NotFound("Historique technique réservé aux administrateurs")
    return history_service.document_history(db, p.tenant_id, document_id, "technical" if kind == "technical" else "business")


@router.get("/objects/{object_id}/history")
def object_history(object_id: uuid.UUID, kind: str = "business", p: Principal = Depends(require("business_object:read")),
                   db: Session = Depends(get_db, scope="function")) -> list[dict[str, Any]]:
    get_owned(db, BusinessObject, p.tenant_id, object_id, label="Object")
    if kind == "technical" and not (p.can("audit:read") or p.can("tenant_settings:administer")):
        raise NotFound("Historique technique réservé aux administrateurs")
    return history_service.object_history(db, p.tenant_id, object_id, "technical" if kind == "technical" else "business")
