"""Event handlers administration (``tenant_settings:administer``)."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models import Document, EventRule, EventRuleRun
from app.repositories.base import get_owned
from app.schemas.common import Message
from app.security.context import Principal, require
from app.services import event_rules

router = APIRouter(prefix="/automation", tags=["Event handlers"])
ADMIN = "tenant_settings:administer"


class RuleIn(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    event: str
    conditions: dict[str, Any] = Field(default_factory=dict)
    actions: list[dict[str, Any]] = Field(min_length=1, max_length=20)
    position: int = 0
    is_active: bool = True


def _out(r: EventRule) -> dict[str, Any]:
    return {"id": str(r.id), "service_id": str(r.service_id) if r.service_id else None, "name": r.name, "event": r.event, "conditions": r.conditions, "actions": r.actions,
            "position": r.position, "is_active": r.is_active, "run_count": r.run_count, "last_run_at": r.last_run_at}


@router.get("/catalogue")
def catalogue(p: Principal = Depends(require(ADMIN))) -> dict[str, Any]:
    return {"events": event_rules.EVENTS, "actions": event_rules.ACTIONS}


@router.get("/rules")
def list_rules(p: Principal = Depends(require(ADMIN)), db: Session = Depends(get_db, scope="function")) -> list[dict[str, Any]]:
    rows = db.scalars(select(EventRule).where(
        EventRule.tenant_id == p.tenant_id,
        EventRule.service_id.is_(None) if p.service_id is None else
        (EventRule.service_id.is_(None) | (EventRule.service_id == p.service_id)),
    ).order_by(EventRule.event, EventRule.position))
    return [_out(r) for r in rows]


@router.post("/rules", status_code=201)
def create_rule(body: RuleIn, p: Principal = Depends(require(ADMIN)), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    cond, actions = event_rules.validate(db, p.tenant_id, body.event, body.conditions, body.actions)
    r = EventRule(tenant_id=p.tenant_id, service_id=p.service_id, name=body.name.strip(), event=body.event, conditions=cond, actions=actions,
                  position=body.position, is_active=body.is_active, created_by=p.user.id)
    db.add(r)
    db.flush()
    p.audit(db, "automation.rule_created", resource_type="event_rule", resource_id=r.id, details={"event": r.event})
    db.commit()
    return _out(r)


@router.put("/rules/{rule_id}")
def update_rule(rule_id: uuid.UUID, body: RuleIn, p: Principal = Depends(require(ADMIN)), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    r = get_owned(db, EventRule, p.tenant_id, rule_id, label="Rule")
    r.conditions, r.actions = event_rules.validate(db, p.tenant_id, body.event, body.conditions, body.actions)
    r.name, r.event, r.position, r.is_active = body.name.strip(), body.event, body.position, body.is_active
    p.audit(db, "automation.rule_updated", resource_type="event_rule", resource_id=r.id)
    db.commit()
    return _out(r)


@router.delete("/rules/{rule_id}", response_model=Message)
def delete_rule(rule_id: uuid.UUID, p: Principal = Depends(require(ADMIN)), db: Session = Depends(get_db, scope="function")) -> Message:
    db.delete(get_owned(db, EventRule, p.tenant_id, rule_id, label="Rule"))
    p.audit(db, "automation.rule_deleted", resource_type="event_rule", resource_id=rule_id)
    db.commit()
    return Message(message="Rule deleted")


@router.get("/rules/{rule_id}/runs")
def runs(rule_id: uuid.UUID, p: Principal = Depends(require(ADMIN)), db: Session = Depends(get_db, scope="function")) -> list[dict[str, Any]]:
    r = get_owned(db, EventRule, p.tenant_id, rule_id, label="Rule")
    rows = db.scalars(select(EventRuleRun).where(EventRuleRun.rule_id == r.id).order_by(EventRuleRun.created_at.desc()).limit(100))
    return [{"document_id": str(x.document_id) if x.document_id else None, "event": x.event, "status": x.status,
             "detail": x.detail, "created_at": x.created_at} for x in rows]


# ------------------------------------------------------------------ AI-assisted configuration and script testing
class AssistIn(BaseModel):
    kind: str = Field(pattern="^(rule|script|workflow)$")
    request: str = Field(min_length=5, max_length=4000)


@router.post("/assist")
def assist(body: AssistIn, p: Principal = Depends(require("tenant_settings:administer")),
           db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    """Draft a rule, a script or a workflow from a description (or from C# / pseudo-code). Nothing is saved."""
    from app.services import config_assistant

    out = config_assistant.assist(db, p.tenant_id, p.user.id, body.kind, body.request)
    db.commit()
    return out


class ScriptTestIn(BaseModel):
    script: str = Field(min_length=1, max_length=8000)
    document_id: uuid.UUID | None = None


@router.post("/script/test")
def test_script(body: ScriptTestIn, p: Principal = Depends(require("tenant_settings:administer")),
                db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    from app.services import config_assistant

    if body.document_id:
        get_owned(db, Document, p.tenant_id, body.document_id, label="Document")
    return config_assistant.dry_run_script(db, p.tenant_id, body.script, body.document_id)
