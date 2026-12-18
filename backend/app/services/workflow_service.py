"""Phase 5 workflow engine: definitions, instances, tasks, decisions, reminders and escalations."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.core.errors import Conflict, Forbidden, ValidationFailed
from app.core.logging import get_logger
from app.database.session import session_scope
from app.models import (
    Document,
    DocumentMetadataValue,
    DocumentStatus,
    DocumentType,
    Group,
    GroupMember,
    InstanceStatus,
    MembershipStatus,
    MetadataDefinition,
    Role,
    TaskStatus,
    User,
    UserRole,
    UserTenant,
    WorkflowDefinition,
    WorkflowInstance,
    WorkflowTask,
)
from app.repositories.base import get_owned
from app.services import audit_service
from app.services.notification_service import notify

log = get_logger(__name__)

OPS = {"eq", "neq", "gt", "gte", "lt", "lte", "contains"}
MAX_STEPS = 20


# ------------------------------------------------------------- definitions
def _check_assignee(db: Session, tenant_id: uuid.UUID, a: Any, label: str) -> dict[str, str]:
    if not isinstance(a, dict) or a.get("kind") not in ("user", "role", "group") or not a.get("id"):
        raise ValidationFailed(f"{label}: assignee must be {{kind: user|role|group, id}}", code="invalid_workflow")
    try:
        obj_id = uuid.UUID(str(a["id"]))
    except ValueError as exc:
        raise ValidationFailed(f"{label}: invalid id", code="invalid_workflow") from exc
    if a["kind"] == "user":
        if not db.scalar(select(UserTenant.id).where(UserTenant.tenant_id == tenant_id, UserTenant.user_id == obj_id)):
            raise ValidationFailed(f"{label}: user is not a member of this organisation", code="invalid_workflow")
    else:
        get_owned(db, Role if a["kind"] == "role" else Group, tenant_id, obj_id, label=label)
    return {"kind": a["kind"], "id": str(obj_id)}


def validate_definition(db: Session, tenant_id: uuid.UUID, trigger: dict[str, Any],
                        steps: list[dict[str, Any]]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    mode = trigger.get("mode", "manual")
    if mode not in ("manual", "on_publish"):
        raise ValidationFailed("trigger.mode must be manual or on_publish", code="invalid_workflow")
    out_trigger: dict[str, Any] = {"mode": mode, "document_type_id": None, "conditions": []}
    if trigger.get("document_type_id"):
        dtype = get_owned(db, DocumentType, tenant_id, uuid.UUID(str(trigger["document_type_id"])), label="Document type")
        out_trigger["document_type_id"] = str(dtype.id)
    for c in trigger.get("conditions") or []:
        if not isinstance(c, dict) or c.get("op") not in OPS or not c.get("field"):
            raise ValidationFailed("Each condition needs field, op (eq, neq, gt, gte, lt, lte, contains) and value",
                                   code="invalid_workflow")
        out_trigger["conditions"].append({"field": str(c["field"])[:80], "op": c["op"], "value": c.get("value")})
    if not steps:
        raise ValidationFailed("A workflow needs at least one step", code="invalid_workflow")
    if len(steps) > MAX_STEPS:
        raise ValidationFailed(f"At most {MAX_STEPS} steps", code="invalid_workflow")
    out_steps = []
    for i, st in enumerate(steps, start=1):
        name = str(st.get("name") or "").strip()[:160] or f"Étape {i}"
        due = st.get("due_hours")
        if due is not None and not (isinstance(due, int | float) and 1 <= due <= 24 * 90):
            raise ValidationFailed(f"{name}: due_hours must be between 1 and 2160", code="invalid_workflow")
        remind = st.get("remind_before_hours")
        out_steps.append({
            "name": name,
            "assignee": _check_assignee(db, tenant_id, st.get("assignee"), name),
            "mode": "all" if st.get("mode") == "all" else "any",
            "due_hours": due,
            "remind_before_hours": remind if isinstance(remind, int | float) and remind > 0 else None,
            "escalate_to": _check_assignee(db, tenant_id, st["escalate_to"], f"{name} (escalation)")
            if st.get("escalate_to") else None,
        })
    return out_trigger, out_steps


# ------------------------------------------------------------- assignees
def resolve_assignees(db: Session, tenant_id: uuid.UUID, a: dict[str, Any]) -> list[uuid.UUID]:
    obj_id = uuid.UUID(str(a["id"]))
    active = select(UserTenant.user_id).where(UserTenant.tenant_id == tenant_id,
                                              UserTenant.status == MembershipStatus.active)
    if a["kind"] == "user":
        stmt = select(User.id).where(User.id == obj_id)
    elif a["kind"] == "role":
        stmt = select(UserRole.user_id).where(UserRole.tenant_id == tenant_id, UserRole.role_id == obj_id)
    else:
        stmt = select(GroupMember.user_id).where(GroupMember.tenant_id == tenant_id, GroupMember.group_id == obj_id)
    ids = set(db.scalars(stmt))
    return list(db.scalars(active.where(UserTenant.user_id.in_(ids)))) if ids else []


# ------------------------------------------------------------- conditions
def _num(v: Any) -> Decimal | None:
    try:
        return Decimal(str(v).replace(",", ".").replace(" ", ""))
    except (InvalidOperation, ValueError):
        return None


def condition_holds(value: Any, op: str, expected: Any) -> bool:
    if value is None:
        return op == "neq" and expected is not None
    a, b = _num(value), _num(expected)
    if a is not None and b is not None:
        return {"eq": a == b, "neq": a != b, "gt": a > b, "gte": a >= b, "lt": a < b, "lte": a <= b,
                "contains": str(expected).lower() in str(value).lower()}[op]
    sa, sb = str(value).lower(), str(expected).lower()
    return {"eq": sa == sb, "neq": sa != sb, "gt": sa > sb, "gte": sa >= sb, "lt": sa < sb, "lte": sa <= sb,
            "contains": sb in sa}[op]


def matches(db: Session, doc: Document, trigger: dict[str, Any]) -> bool:
    if trigger.get("document_type_id") and str(doc.document_type_id) != trigger["document_type_id"]:
        return False
    conditions = trigger.get("conditions") or []
    if not conditions:
        return True
    values = dict(db.execute(
        select(MetadataDefinition.technical_name, DocumentMetadataValue.value)
        .join(MetadataDefinition, MetadataDefinition.id == DocumentMetadataValue.definition_id)
        .where(DocumentMetadataValue.document_id == doc.id)).all())
    return all(condition_holds(values.get(c["field"]), c["op"], c.get("value")) for c in conditions)


# ------------------------------------------------------------- engine
def _open_step(db: Session, inst: WorkflowInstance, index: int, doc: Document) -> None:
    step = inst.steps[index]
    users = resolve_assignees(db, inst.tenant_id, step["assignee"])
    if not users:
        raise ValidationFailed(f"Step « {step['name']} » has no active assignee", code="no_assignee")
    due = datetime.now(UTC) + timedelta(hours=step["due_hours"]) if step.get("due_hours") else None
    inst.current_step = index
    for uid in users:
        db.add(WorkflowTask(tenant_id=inst.tenant_id, instance_id=inst.id, step_index=index, step_name=step["name"],
                            assignee_id=uid, due_at=due))
    db.flush()
    notify(db, inst.tenant_id, users, kind="workflow_task", title=f"À approuver : {doc.title}",
           body=f"Circuit « {inst.definition_name} » — étape « {step['name']} »"
                + (f", à traiter avant le {due:%d/%m/%Y %H:%M} UTC" if due else ""),
           link="/tasks", data={"instance_id": str(inst.id), "document_id": str(doc.id)})


def start(db: Session, doc: Document, definition: WorkflowDefinition, *, user_id: uuid.UUID | None,
          trigger: str = "manual") -> WorkflowInstance:
    if not definition.is_active:
        raise Conflict("This workflow is inactive", code="workflow_inactive")
    if doc.deleted_at is not None or doc.status in (DocumentStatus.archived, DocumentStatus.rejected):
        raise Conflict("Workflows cannot start on a trashed, archived or rejected document", code="document_closed")
    running = db.scalar(select(WorkflowInstance.id).where(
        WorkflowInstance.document_id == doc.id, WorkflowInstance.definition_id == definition.id,
        WorkflowInstance.status == InstanceStatus.running))
    if running:
        raise Conflict("This workflow is already running on the document", code="workflow_running")
    inst = WorkflowInstance(tenant_id=doc.tenant_id, definition_id=definition.id, definition_name=definition.name,
                            definition_version=definition.version, document_id=doc.id, steps=definition.steps,
                            reject_document=definition.reject_document, started_by=user_id, trigger=trigger)
    db.add(inst)
    db.flush()
    _open_step(db, inst, 0, doc)
    audit_service.record(db, action="workflow.started", tenant_id=doc.tenant_id, actor_user_id=user_id,
                         resource_type="document", resource_id=doc.id,
                         details={"instance_id": str(inst.id), "workflow": definition.name, "trigger": trigger})
    return inst


def _finish(db: Session, inst: WorkflowInstance, status: InstanceStatus, doc: Document, actor: uuid.UUID | None) -> None:
    inst.status = status
    inst.finished_at = datetime.now(UTC)
    for t in inst.tasks:
        if t.status == TaskStatus.pending:
            t.status = TaskStatus.cancelled
    if status == InstanceStatus.rejected and inst.reject_document:
        doc.status = DocumentStatus.rejected
    if status in (InstanceStatus.approved, InstanceStatus.rejected):
        from app.services.webhook_service import document_payload, emit

        emit(db, inst.tenant_id, f"workflow.{status.value}",
             {"instance_id": str(inst.id), "workflow": inst.definition_name, "document": document_payload(doc)})
    if inst.started_by:
        label = {"approved": "approuvé", "rejected": "refusé", "cancelled": "annulé"}[status.value]
        notify(db, inst.tenant_id, [inst.started_by], kind="workflow_result",
               title=f"Circuit {label} : {doc.title}", body=f"Circuit « {inst.definition_name} »",
               link=f"/documents/{doc.id}", data={"instance_id": str(inst.id)})
    audit_service.record(db, action=f"workflow.{status.value}", tenant_id=inst.tenant_id, actor_user_id=actor,
                         resource_type="document", resource_id=doc.id, details={"instance_id": str(inst.id)})


def decide(db: Session, task: WorkflowTask, *, user_id: uuid.UUID, approve: bool, comment: str | None) -> WorkflowInstance:
    if task.assignee_id != user_id:
        raise Forbidden("This task is assigned to someone else", code="not_assignee")
    if task.status != TaskStatus.pending:
        raise Conflict("This task has already been decided", code="task_closed")
    inst = task.instance
    if inst.status != InstanceStatus.running:
        raise Conflict("This workflow is no longer running", code="workflow_closed")
    if not approve and not (comment or "").strip():
        raise ValidationFailed("A comment is required to reject", code="comment_required")
    doc = db.get(Document, inst.document_id)
    assert doc is not None
    now = datetime.now(UTC)
    task.status = TaskStatus.approved if approve else TaskStatus.rejected
    task.decided_by, task.decided_at, task.comment = user_id, now, (comment or "").strip()[:4000] or None
    audit_service.record(db, action="workflow.task_" + ("approved" if approve else "rejected"), tenant_id=inst.tenant_id,
                         actor_user_id=user_id, resource_type="document", resource_id=doc.id,
                         details={"instance_id": str(inst.id), "step": task.step_name, "comment": task.comment})
    if not approve:
        _finish(db, inst, InstanceStatus.rejected, doc, user_id)
        db.flush()
        return inst
    step = inst.steps[task.step_index]
    siblings = [t for t in inst.tasks if t.step_index == task.step_index and not t.is_escalation]
    done = step.get("mode") != "all" or all(t.status == TaskStatus.approved for t in siblings) or task.is_escalation
    if not done:
        db.flush()
        return inst
    for t in inst.tasks:
        if t.step_index == task.step_index and t.status == TaskStatus.pending:
            t.status = TaskStatus.cancelled
    if task.step_index + 1 < len(inst.steps):
        _open_step(db, inst, task.step_index + 1, doc)
    else:
        _finish(db, inst, InstanceStatus.approved, doc, user_id)
    db.flush()
    return inst


def cancel(db: Session, inst: WorkflowInstance, *, user_id: uuid.UUID) -> None:
    if inst.status != InstanceStatus.running:
        raise Conflict("This workflow is no longer running", code="workflow_closed")
    doc = db.get(Document, inst.document_id)
    assert doc is not None
    _finish(db, inst, InstanceStatus.cancelled, doc, user_id)
    db.flush()


def auto_start(db: Session, doc: Document) -> list[WorkflowInstance]:
    """Start every active ``on_publish`` workflow whose trigger matches the document."""
    started = []
    for d in db.scalars(select(WorkflowDefinition).where(WorkflowDefinition.tenant_id == doc.tenant_id,
                                                         WorkflowDefinition.is_active.is_(True))):
        if (d.trigger or {}).get("mode") != "on_publish" or not matches(db, doc, d.trigger):
            continue
        try:
            started.append(start(db, doc, d, user_id=None, trigger="automatic"))
        except (Conflict, ValidationFailed) as exc:
            log.warning("workflow_autostart_skipped", extra={"workflow": d.name, "reason": exc.message})
    return started


# ------------------------------------------------------------- sweep
def sweep(now: datetime | None = None) -> dict[str, int]:
    """Reminders before the deadline and escalation once overdue — every tenant (platform job)."""
    now = now or datetime.now(UTC)
    reminded = escalated = 0
    with session_scope(bypass_rls=True) as db:
        rows = db.execute(select(WorkflowTask, WorkflowInstance, Document)
                          .join(WorkflowInstance, WorkflowInstance.id == WorkflowTask.instance_id)
                          .join(Document, Document.id == WorkflowInstance.document_id)
                          .where(WorkflowTask.status == TaskStatus.pending, WorkflowTask.due_at.is_not(None),
                                 WorkflowInstance.status == InstanceStatus.running)).all()
        for task, inst, doc in rows:
            step = inst.steps[task.step_index]
            before = step.get("remind_before_hours")
            if before and task.reminded_at is None and now >= task.due_at - timedelta(hours=before) and now < task.due_at:
                notify(db, task.tenant_id, [task.assignee_id], kind="workflow_reminder",
                       title=f"Rappel : {doc.title} à traiter avant le {task.due_at:%d/%m %H:%M} UTC",
                       body=f"Circuit « {inst.definition_name} » — étape « {task.step_name} »", link="/tasks")
                task.reminded_at = now
                reminded += 1
            if now >= task.due_at and task.escalated_at is None and not task.is_escalation:
                task.escalated_at = now
                target = step.get("escalate_to")
                users = resolve_assignees(db, task.tenant_id, target) if target else []
                existing = {t.assignee_id for t in inst.tasks if t.step_index == task.step_index}
                new_users = [u for u in users if u not in existing]
                for uid in new_users:
                    db.add(WorkflowTask(tenant_id=task.tenant_id, instance_id=inst.id, step_index=task.step_index,
                                        step_name=task.step_name, assignee_id=uid, is_escalation=True,
                                        due_at=now + timedelta(hours=step.get("due_hours") or 24)))
                notify(db, task.tenant_id, new_users or [task.assignee_id], kind="workflow_escalation",
                       title=f"En retard : {doc.title}",
                       body=f"L'étape « {task.step_name} » du circuit « {inst.definition_name} » a dépassé son échéance.",
                       link="/tasks")
                escalated += 1
    return {"reminded": reminded, "escalated": escalated}


# ------------------------------------------------------------- views
def task_out(db: Session, t: WorkflowTask, names: dict[uuid.UUID, str] | None = None) -> dict[str, Any]:
    names = names or {}
    inst = t.instance
    doc = db.get(Document, inst.document_id)
    overdue = bool(t.due_at and t.status == TaskStatus.pending and t.due_at < datetime.now(UTC))
    return {"id": str(t.id), "instance_id": str(inst.id), "workflow": inst.definition_name, "step_index": t.step_index,
            "step_name": t.step_name, "steps_total": len(inst.steps), "status": t.status.value, "due_at": t.due_at,
            "overdue": overdue, "is_escalation": t.is_escalation, "assignee_id": str(t.assignee_id),
            "assignee_name": names.get(t.assignee_id), "decided_by_name": names.get(t.decided_by) if t.decided_by else None,
            "decided_at": t.decided_at, "comment": t.comment, "created_at": t.created_at,
            "document": {"id": str(doc.id), "title": doc.title, "status": doc.status.value,
                         "document_type": doc.document_type.name if doc.document_type else None} if doc else None}


def instance_out(db: Session, inst: WorkflowInstance) -> dict[str, Any]:
    ids = [t.assignee_id for t in inst.tasks] + [t.decided_by for t in inst.tasks if t.decided_by] + [inst.started_by]
    names = dict(db.execute(select(User.id, User.full_name).where(User.id.in_([i for i in ids if i]))).all())
    return {"id": str(inst.id), "definition_id": str(inst.definition_id) if inst.definition_id else None,
            "workflow": inst.definition_name, "version": inst.definition_version, "status": inst.status.value,
            "current_step": inst.current_step, "steps": inst.steps, "trigger": inst.trigger,
            "started_by_name": names.get(inst.started_by) if inst.started_by else None,
            "created_at": inst.created_at, "finished_at": inst.finished_at,
            "tasks": [task_out(db, t, names) for t in inst.tasks]}


def open_tasks_for(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID, *, status: str = "pending") -> list[WorkflowTask]:
    cond = [WorkflowTask.tenant_id == tenant_id, WorkflowTask.assignee_id == user_id]
    if status == "pending":
        cond.append(WorkflowTask.status == TaskStatus.pending)
    else:
        cond.append(WorkflowTask.status != TaskStatus.pending)
    return list(db.scalars(select(WorkflowTask).where(and_(*cond))
                           .order_by(WorkflowTask.due_at.asc().nulls_last(), WorkflowTask.created_at.desc()).limit(200)))
