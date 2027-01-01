"""Phase 5 API: workflow designer, instances on documents, task inbox, decisions, notifications."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.errors import Forbidden, ValidationFailed
from app.database.session import get_db
from app.models import (
    Document,
    InstanceStatus,
    Notification,
    TaskStatus,
    User,
    WorkflowDefinition,
    WorkflowInstance,
    WorkflowTask,
)
from app.repositories.base import get_owned
from app.schemas.common import Message
from app.security.context import Principal, require
from app.services import workflow_service
from app.services.license_service import require_module
from app.services.notification_service import email_configured

router = APIRouter(tags=["Workflows"])


class Assignee(BaseModel):
    kind: Literal["user", "role", "group"]
    id: uuid.UUID


class StepIn(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    assignee: Assignee
    mode: Literal["any", "all"] = "any"
    due_hours: int | None = Field(default=None, ge=1, le=2160)
    remind_before_hours: int | None = Field(default=None, ge=1, le=720)
    escalate_to: Assignee | None = None
    mail_template: dict[str, str] | None = Field(default=None, description="{subject, body} pre-filled when mailing")


class Condition(BaseModel):
    field: str = Field(min_length=1, max_length=80)
    op: Literal["eq", "neq", "gt", "gte", "lt", "lte", "contains"]
    value: Any = None


class TriggerIn(BaseModel):
    mode: Literal["manual", "on_publish"] = "manual"
    document_type_id: uuid.UUID | None = None
    conditions: list[Condition] = Field(default_factory=list, max_length=10)
    starter_role_ids: list[uuid.UUID] = Field(default_factory=list, max_length=20)


class DefinitionIn(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=1000)
    is_active: bool = True
    trigger: TriggerIn = Field(default_factory=TriggerIn)
    kind: Literal["approval", "state_machine"] = "approval"
    steps: list[StepIn] = Field(default_factory=list, max_length=20)
    states: list[dict[str, Any]] = Field(default_factory=list, max_length=50)
    transitions: list[dict[str, Any]] = Field(default_factory=list, max_length=200)
    reject_document: bool = True


class TransitionIn(BaseModel):
    comment: str | None = Field(default=None, max_length=4000)


class DecisionIn(BaseModel):
    decision: Literal["approve", "reject", "hold"]
    follow_up_days: int | None = Field(default=None, ge=1, le=90)
    comment: str | None = Field(default=None, max_length=4000)


class StartIn(BaseModel):
    definition_id: uuid.UUID


def _definition_out(d: WorkflowDefinition, running: int = 0) -> dict[str, Any]:
    return {"id": str(d.id), "name": d.name, "description": d.description, "is_active": d.is_active,
            "version": d.version, "trigger": d.trigger, "steps": d.steps, "reject_document": d.reject_document,
            "kind": d.kind, "states": d.states, "transitions": d.transitions,
            "running_instances": running, "created_at": d.created_at, "updated_at": d.updated_at}


def _apply(db: Session, d: WorkflowDefinition, body: DefinitionIn, tenant_id: uuid.UUID) -> None:
    if body.kind == "state_machine":
        trigger = workflow_service.validate_trigger(db, tenant_id, body.trigger.model_dump(mode="json"))
        states, transitions = workflow_service.validate_state_machine(db, tenant_id, body.states, body.transitions)
        d.steps, d.states, d.transitions = [], states, transitions
    else:
        if not body.steps:
            raise ValidationFailed("A workflow needs at least one step", code="invalid_workflow")
        trigger, steps = workflow_service.validate_definition(
            db, tenant_id, body.trigger.model_dump(mode="json"), [s.model_dump(mode="json") for s in body.steps])
        d.steps, d.states, d.transitions = steps, [], []
    d.kind = body.kind
    d.name, d.description, d.is_active = body.name.strip(), body.description, body.is_active
    d.trigger, d.reject_document = trigger, body.reject_document


@router.get("/workflows/definitions")
def list_definitions(p: Principal = Depends(require("workflow:read")), db: Session = Depends(get_db, scope="function")) -> list[dict]:
    running = dict(db.execute(select(WorkflowInstance.definition_id, func.count()).where(
        WorkflowInstance.tenant_id == p.tenant_id, WorkflowInstance.status == InstanceStatus.running)
        .group_by(WorkflowInstance.definition_id)).all())
    rows = db.scalars(select(WorkflowDefinition).where(WorkflowDefinition.tenant_id == p.tenant_id,
                          WorkflowDefinition.service_id.is_(None) if p.service_id is None else
                          (WorkflowDefinition.service_id.is_(None) | (WorkflowDefinition.service_id == p.service_id)))
                      .order_by(WorkflowDefinition.name))
    return [_definition_out(d, running.get(d.id, 0)) for d in rows]


@router.post("/workflows/definitions", status_code=201, dependencies=[Depends(require_module("workflows"))])
def create_definition(body: DefinitionIn, p: Principal = Depends(require("workflow:create")),
                      db: Session = Depends(get_db, scope="function")) -> dict:
    d = WorkflowDefinition(tenant_id=p.tenant_id, service_id=p.service_id, created_by=p.user.id, name=body.name, trigger={}, steps=[])
    _apply(db, d, body, p.tenant_id)
    db.add(d)
    db.flush()
    p.audit(db, "workflow.definition_created", resource_type="workflow_definition", resource_id=d.id,
            details={"name": d.name, "steps": len(d.steps), "trigger": d.trigger.get("mode")})
    db.commit()
    return _definition_out(d)


@router.put("/workflows/definitions/{definition_id}", dependencies=[Depends(require_module("workflows"))])
def update_definition(definition_id: uuid.UUID, body: DefinitionIn, p: Principal = Depends(require("workflow:update")),
                      db: Session = Depends(get_db, scope="function")) -> dict:
    d = get_owned(db, WorkflowDefinition, p.tenant_id, definition_id, label="Workflow")
    _apply(db, d, body, p.tenant_id)
    d.version += 1  # running instances keep their frozen copy of the previous steps
    p.audit(db, "workflow.definition_updated", resource_type="workflow_definition", resource_id=d.id,
            details={"version": d.version})
    db.commit()
    return _definition_out(d)


@router.delete("/workflows/definitions/{definition_id}", response_model=Message)
def delete_definition(definition_id: uuid.UUID, p: Principal = Depends(require("workflow:delete")),
                      db: Session = Depends(get_db, scope="function")) -> Message:
    d = get_owned(db, WorkflowDefinition, p.tenant_id, definition_id, label="Workflow")
    if db.scalar(select(WorkflowInstance.id).where(WorkflowInstance.definition_id == d.id,
                                                   WorkflowInstance.status == InstanceStatus.running).limit(1)):
        d.is_active = False  # history and running instances are kept
        msg = "Workflow deactivated (instances are still running)"
    else:
        db.delete(d)
        msg = "Workflow deleted"
    p.audit(db, "workflow.definition_deleted", resource_type="workflow_definition", resource_id=definition_id)
    db.commit()
    return Message(message=msg)


@router.get("/documents/{document_id}/workflows")
def document_workflows(document_id: uuid.UUID, p: Principal = Depends(require("document:read", "workflow:read")),
                       db: Session = Depends(get_db, scope="function")) -> list[dict]:
    doc = get_owned(db, Document, p.tenant_id, document_id, include_deleted=True, label="Document")
    rows = db.scalars(select(WorkflowInstance).where(WorkflowInstance.document_id == doc.id,
                                                     WorkflowInstance.tenant_id == p.tenant_id)
                      .order_by(WorkflowInstance.created_at.desc()))
    return [workflow_service.instance_out(db, i, p.user.id) for i in rows]


@router.post("/documents/{document_id}/workflows", status_code=201, dependencies=[Depends(require_module("workflows"))])
def start_workflow(document_id: uuid.UUID, body: StartIn,
                   p: Principal = Depends(require("document:update", "workflow:read")),
                   db: Session = Depends(get_db, scope="function")) -> dict:
    doc = get_owned(db, Document, p.tenant_id, document_id, label="Document")
    d = get_owned(db, WorkflowDefinition, p.tenant_id, body.definition_id, label="Workflow")
    if not workflow_service.can_start(db, d, p.tenant_id, p.user.id):
        raise Forbidden("Your role cannot start this workflow", code="workflow_not_allowed")
    inst = workflow_service.start(db, doc, d, user_id=p.user.id)
    db.commit()
    db.refresh(inst)
    return workflow_service.instance_out(db, inst, p.user.id)


@router.get("/documents/{document_id}/startable-workflows")
def startable_workflows(document_id: uuid.UUID, p: Principal = Depends(require("document:update", "workflow:read")),
                        db: Session = Depends(get_db, scope="function")) -> list[dict]:
    """The workflows this person may start on the document (offered right after an upload)."""
    doc = get_owned(db, Document, p.tenant_id, document_id, label="Document")
    return workflow_service.startable(db, doc, p.user.id, p.service_id)


@router.post("/workflows/instances/{instance_id}/cancel")
def cancel_instance(instance_id: uuid.UUID, p: Principal = Depends(require("workflow:read")),
                    db: Session = Depends(get_db, scope="function")) -> dict:
    inst = get_owned(db, WorkflowInstance, p.tenant_id, instance_id, label="Workflow instance")
    if inst.started_by != p.user.id and "workflow:update" not in p.permissions:
        raise Forbidden("Only the initiator or a workflow manager can cancel", code="permission_denied")
    workflow_service.cancel(db, inst, user_id=p.user.id)
    db.commit()
    return workflow_service.instance_out(db, inst, p.user.id)


@router.post("/workflows/instances/{instance_id}/transitions/{key}")
def fire_transition(instance_id: uuid.UUID, key: str, body: TransitionIn, p: Principal = Depends(require("workflow:read")),
                    db: Session = Depends(get_db, scope="function")) -> dict:
    inst = get_owned(db, WorkflowInstance, p.tenant_id, instance_id, label="Workflow instance")
    get_owned(db, Document, p.tenant_id, inst.document_id, label="Document")  # access matrix applies
    workflow_service.fire(db, inst, key, user_id=p.user.id, comment=body.comment)
    db.commit()
    return workflow_service.instance_out(db, inst, p.user.id)


@router.get("/workflows/my-documents")
def my_workflow_documents(p: Principal = Depends(require("workflow:read", "document:read")),
                          db: Session = Depends(get_db, scope="function")) -> list[dict]:
    """Documents in running workflows that the user may see: started by them, waiting for them, or open to them."""
    from app.security.doc_access import condition

    rows = db.execute(select(WorkflowInstance, Document).join(Document, Document.id == WorkflowInstance.document_id)
                      .where(WorkflowInstance.tenant_id == p.tenant_id, WorkflowInstance.status == InstanceStatus.running,
                             Document.deleted_at.is_(None), condition(db))
                      .order_by(WorkflowInstance.updated_at.desc()).limit(300)).all()
    out = []
    for inst, doc in rows:
        actions = workflow_service.available_transitions(db, inst, p.user.id)
        pending = [t for t in inst.tasks if t.assignee_id == p.user.id and t.status == TaskStatus.pending]
        if inst.started_by != p.user.id and not actions and not pending:
            continue
        state = next((s["name"] for s in inst.states if s["key"] == inst.current_state), None) if inst.kind == "state_machine" \
            else (inst.steps[inst.current_step]["name"] if inst.steps else None)
        out.append({"instance_id": str(inst.id), "workflow": inst.definition_name, "kind": inst.kind, "state": state,
                    "document": {"id": str(doc.id), "title": doc.title, "status": doc.status.value,
                                 "document_type": doc.document_type.name if doc.document_type else None},
                    "available_transitions": actions, "pending_task_id": str(pending[0].id) if pending else None,
                    "started_by_me": inst.started_by == p.user.id, "updated_at": inst.updated_at})
    return out


@router.get("/workflows/tasks")
def my_tasks(status: Literal["pending", "done"] = "pending", p: Principal = Depends(require("workflow:read")),
             db: Session = Depends(get_db, scope="function")) -> list[dict]:
    tasks = workflow_service.open_tasks_for(db, p.tenant_id, p.user.id, status=status)
    ids = [t.decided_by for t in tasks if t.decided_by] + [p.user.id]
    names = dict(db.execute(select(User.id, User.full_name).where(User.id.in_(ids))).all())
    return [workflow_service.task_out(db, t, names) for t in tasks]


@router.post("/workflows/tasks/{task_id}/decision")
def decide(task_id: uuid.UUID, body: DecisionIn, p: Principal = Depends(require("workflow:read")),
           db: Session = Depends(get_db, scope="function")) -> dict:
    task = get_owned(db, WorkflowTask, p.tenant_id, task_id, label="Task")
    if body.decision == "hold":
        inst = workflow_service.hold_task(db, task, user_id=p.user.id, reason=body.comment, follow_up_days=body.follow_up_days)
    else:
        inst = workflow_service.decide(db, task, user_id=p.user.id, approve=body.decision == "approve", comment=body.comment)
    db.commit()
    return workflow_service.instance_out(db, inst, p.user.id)


@router.get("/workflows/overview")
def overview(p: Principal = Depends(require("workflow:read")), db: Session = Depends(get_db, scope="function")) -> dict:
    now = datetime.now().astimezone()
    tasks = workflow_service.open_tasks_for(db, p.tenant_id, p.user.id, status="pending")
    from app.security.doc_access import condition

    service_id = db.info.get("service_id")
    service_scope = (Document.service_id.is_(None) if service_id is None else
                     (Document.service_id.is_(None) | (Document.service_id == service_id)))
    running = db.scalar(select(func.count()).select_from(WorkflowInstance)
                        .join(Document, Document.id == WorkflowInstance.document_id)
                        .where(WorkflowInstance.tenant_id == p.tenant_id,
                               WorkflowInstance.status == InstanceStatus.running,
                               service_scope, condition(db))) or 0
    return {
        "my_pending": len(tasks),
        "my_overdue": sum(1 for task in tasks if task.due_at and task.due_at < now),
        "running": running,
        "email_configured": email_configured(),
    }


# ------------------------------------------------------------- notifications
@router.get("/notifications")
def notifications(unread: bool = False, limit: int = Query(30, ge=1, le=100), p: Principal = Depends(require()),
                  db: Session = Depends(get_db, scope="function")) -> dict:
    cond = [Notification.tenant_id == p.tenant_id, Notification.user_id == p.user.id]
    count = db.scalar(select(func.count()).select_from(Notification).where(*cond, Notification.is_read.is_(False))) or 0
    stmt = select(Notification).where(*cond)
    if unread:
        stmt = stmt.where(Notification.is_read.is_(False))
    rows = db.scalars(stmt.order_by(Notification.created_at.desc()).limit(limit))
    return {"unread": count, "items": [{"id": str(n.id), "kind": n.kind, "title": n.title, "body": n.body,
                                        "link": n.link, "is_read": n.is_read, "created_at": n.created_at}
                                       for n in rows]}


@router.post("/notifications/read", response_model=Message)
def mark_read(ids: list[uuid.UUID] | None = None, p: Principal = Depends(require()),
              db: Session = Depends(get_db, scope="function")) -> Message:
    stmt = update(Notification).where(Notification.tenant_id == p.tenant_id, Notification.user_id == p.user.id,
                                      Notification.is_read.is_(False))
    if ids:
        stmt = stmt.where(Notification.id.in_(ids))
    db.execute(stmt.values(is_read=True))
    db.commit()
    return Message(message="ok")
