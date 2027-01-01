"""Phase 5 workflow engine: definitions, instances, tasks, decisions, reminders and escalations."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import and_, or_, select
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
    TenantServiceMember,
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
        if not db.scalar(select(UserTenant.id).where(UserTenant.tenant_id == tenant_id,
                                                     UserTenant.user_id == obj_id,
                                                     UserTenant.status == MembershipStatus.active)):
            raise ValidationFailed(f"{label}: user is not an active member of this organisation", code="invalid_workflow")
        service_id = db.info.get("service_id")
        if service_id is not None and not db.scalar(select(TenantServiceMember.id).where(
            TenantServiceMember.tenant_id == tenant_id, TenantServiceMember.service_id == service_id,
            TenantServiceMember.user_id == obj_id,
        )):
            raise ValidationFailed(f"{label}: user is not assigned to the active service", code="invalid_workflow")
    else:
        get_owned(db, Role if a["kind"] == "role" else Group, tenant_id, obj_id, label=label)
    return {"kind": a["kind"], "id": str(obj_id)}


def validate_trigger(db: Session, tenant_id: uuid.UUID, trigger: dict[str, Any]) -> dict[str, Any]:
    out, _ = validate_definition(db, tenant_id, trigger, None)
    return out


def validate_definition(db: Session, tenant_id: uuid.UUID, trigger: dict[str, Any],
                        steps: list[dict[str, Any]] | None) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    mode = trigger.get("mode", "manual")
    if mode not in ("manual", "on_publish"):
        raise ValidationFailed("trigger.mode must be manual or on_publish", code="invalid_workflow")
    out_trigger: dict[str, Any] = {"mode": mode, "document_type_id": None, "conditions": [], "starter_role_ids": []}
    # who may start the workflow by hand (role ids); empty = anyone who can update the document
    wanted = [str(r) for r in (trigger.get("starter_role_ids") or [])][:20]
    if wanted:
        from app.models import Role

        valid = {str(r) for r in db.scalars(select(Role.id).where(Role.tenant_id == tenant_id, Role.id.in_([uuid.UUID(w) for w in wanted])))}
        out_trigger["starter_role_ids"] = [w for w in wanted if w in valid]
    if trigger.get("document_type_id"):
        dtype = get_owned(db, DocumentType, tenant_id, uuid.UUID(str(trigger["document_type_id"])), label="Document type")
        out_trigger["document_type_id"] = str(dtype.id)
    for c in trigger.get("conditions") or []:
        if not isinstance(c, dict) or c.get("op") not in OPS or not c.get("field"):
            raise ValidationFailed("Each condition needs field, op (eq, neq, gt, gte, lt, lte, contains) and value",
                                   code="invalid_workflow")
        out_trigger["conditions"].append({"field": str(c["field"])[:80], "op": c["op"], "value": c.get("value")})
    if steps is None:
        return out_trigger, []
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
            "mail_template": _mail_template(st.get("mail_template")),
        })
    return out_trigger, out_steps


def _mail_template(t: Any) -> dict[str, str] | None:
    """Pre-filled e-mail used when a document is sent by mail while it sits at this step/state."""
    if not isinstance(t, dict) or not (t.get("subject") or t.get("body")):
        return None
    return {"subject": str(t.get("subject") or "")[:200], "body": str(t.get("body") or "")[:4000]}


# ------------------------------------------------------------- assignees
def resolve_assignees(db: Session, tenant_id: uuid.UUID, a: dict[str, Any]) -> list[uuid.UUID]:
    obj_id = uuid.UUID(str(a["id"]))
    active = select(UserTenant.user_id).where(UserTenant.tenant_id == tenant_id,
                                              UserTenant.status == MembershipStatus.active)
    service_id = db.info.get("service_id")
    if service_id is not None:
        active = active.where(UserTenant.user_id.in_(select(TenantServiceMember.user_id).where(
            TenantServiceMember.tenant_id == tenant_id, TenantServiceMember.service_id == service_id)))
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


def can_start(db: Session, definition: WorkflowDefinition, tenant_id: uuid.UUID, user_id: uuid.UUID) -> bool:
    """Manual start allowed when the workflow names no starter role, or the person holds one of them."""
    allowed = (definition.trigger or {}).get("starter_role_ids") or []
    if not allowed:
        return True
    from app.models import UserRole

    mine = {str(r) for r in db.scalars(select(UserRole.role_id).where(UserRole.tenant_id == tenant_id, UserRole.user_id == user_id))}
    return bool(mine & set(allowed))


def startable(db: Session, doc: Document, user_id: uuid.UUID, service_id: uuid.UUID | None) -> list[dict[str, Any]]:
    """Workflows this person may start on this document: active, in their service scope, for the document's type (or
    any type), not already running on it, and open to one of their roles."""
    scope = WorkflowDefinition.service_id.is_(None) if service_id is None else \
        (WorkflowDefinition.service_id.is_(None) | (WorkflowDefinition.service_id == service_id))
    running = set(db.scalars(select(WorkflowInstance.definition_id).where(
        WorkflowInstance.document_id == doc.id, WorkflowInstance.status == InstanceStatus.running)))
    out = []
    for d in db.scalars(select(WorkflowDefinition).where(WorkflowDefinition.tenant_id == doc.tenant_id, WorkflowDefinition.is_active, scope)
                        .order_by(WorkflowDefinition.name)):
        wanted_type = (d.trigger or {}).get("document_type_id")
        if wanted_type and (not doc.document_type_id or str(doc.document_type_id) != wanted_type):
            continue
        if d.id in running or not can_start(db, d, doc.tenant_id, user_id):
            continue
        stages = [s.get("name") for s in d.steps] if d.kind != "state_machine" else [s.get("name") for s in d.states]
        out.append({"id": str(d.id), "name": d.name, "description": d.description, "kind": d.kind,
                    "stages": [s for s in stages if s][:8], "for_type": bool(wanted_type),
                    "automatic": (d.trigger or {}).get("mode") == "on_publish"})
    out.sort(key=lambda x: (not x["for_type"], x["name"].lower()))
    return out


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
    if definition.kind == "state_machine":
        inst = start_state_machine(db, doc, definition, user_id=user_id, trigger=trigger)
        audit_service.record(db, action="workflow.started", tenant_id=doc.tenant_id, actor_user_id=user_id,
                             resource_type="document", resource_id=doc.id,
                             details={"instance_id": str(inst.id), "workflow": definition.name, "trigger": trigger})
        return inst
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


def hold_task(db: Session, task: WorkflowTask, *, user_id: uuid.UUID, reason: str | None,
              follow_up_days: int | None = None) -> WorkflowInstance:
    """Put the document on hold at this step: the task stays open, the reason and a follow-up date are recorded."""
    if task.step_index == AUTO:
        raise Conflict("Ce document vous est affecté dans un workflow à états : utilisez ses transitions", code="use_transitions")
    from app.services.document_service import set_reason

    if task.assignee_id != user_id:
        raise Forbidden("This task is assigned to someone else", code="not_assignee")
    if task.status != TaskStatus.pending or task.instance.status != InstanceStatus.running:
        raise Conflict("This task has already been decided", code="task_closed")
    doc = db.get(Document, task.instance.document_id)
    assert doc is not None
    set_reason(db, doc, "on_hold", reason, user_id, follow_up_days)
    audit_service.record(db, action="workflow.task_on_hold", tenant_id=task.tenant_id, actor_user_id=user_id,
                         resource_type="document", resource_id=doc.id,
                         details={"instance_id": str(task.instance_id), "step": task.step_name, "reason": doc.status_reason})
    if task.instance.started_by and task.instance.started_by != user_id:
        notify(db, task.tenant_id, [task.instance.started_by], kind="workflow_info",
               title=f"Mis en attente : {doc.title}", body=f"Motif : {doc.status_reason}", link=f"/documents/{doc.id}")
    db.flush()
    return task.instance


def decide(db: Session, task: WorkflowTask, *, user_id: uuid.UUID, approve: bool, comment: str | None) -> WorkflowInstance:
    if task.step_index == AUTO:
        raise Conflict("Ce document vous est affecté dans un workflow à états : ouvrez-le et choisissez l'action à faire", code="use_transitions")
    if task.assignee_id != user_id:
        raise Forbidden("This task is assigned to someone else", code="not_assignee")
    if task.status != TaskStatus.pending:
        raise Conflict("This task has already been decided", code="task_closed")
    inst = task.instance
    if inst.status != InstanceStatus.running:
        raise Conflict("This workflow is no longer running", code="workflow_closed")
    if not approve and not (comment or "").strip():
        raise ValidationFailed("A reason is required to reject", code="comment_required")
    doc = db.get(Document, inst.document_id)
    assert doc is not None
    now = datetime.now(UTC)
    task.status = TaskStatus.approved if approve else TaskStatus.rejected
    if approve and doc.status_reason_kind == "on_hold":
        from app.services.document_service import clear_reason

        clear_reason(doc)
    task.decided_by, task.decided_at, task.comment = user_id, now, (comment or "").strip()[:4000] or None
    audit_service.record(db, action="workflow.task_" + ("approved" if approve else "rejected"), tenant_id=inst.tenant_id,
                         actor_user_id=user_id, resource_type="document", resource_id=doc.id,
                         details={"instance_id": str(inst.id), "step": task.step_name, "comment": task.comment})
    if not approve:
        from app.services.document_service import set_reason

        set_reason(db, doc, "rejected", task.comment, user_id)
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
    for d in db.scalars(select(WorkflowDefinition).where(
        WorkflowDefinition.tenant_id == doc.tenant_id,
        WorkflowDefinition.is_active.is_(True),
        WorkflowDefinition.service_id.is_(None) if doc.service_id is None else
        or_(WorkflowDefinition.service_id.is_(None), WorkflowDefinition.service_id == doc.service_id),
    )):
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
            db.info["service_id"] = doc.service_id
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
            "kind": "assignment" if t.step_index == AUTO else "approval",
            "overdue": overdue, "is_escalation": t.is_escalation, "assignee_id": str(t.assignee_id),
            "assignee_name": names.get(t.assignee_id), "decided_by_name": names.get(t.decided_by) if t.decided_by else None,
            "decided_at": t.decided_at, "comment": t.comment, "created_at": t.created_at,
            "document": {"id": str(doc.id), "title": doc.title, "status": doc.status.value,
                         "document_type": doc.document_type.name if doc.document_type else None} if doc else None}


def instance_out(db: Session, inst: WorkflowInstance, user_id: uuid.UUID | None = None) -> dict[str, Any]:
    ids = [t.assignee_id for t in inst.tasks] + [t.decided_by for t in inst.tasks if t.decided_by] + [inst.started_by]
    names = dict(db.execute(select(User.id, User.full_name).where(User.id.in_([i for i in ids if i]))).all())
    return {"id": str(inst.id), "definition_id": str(inst.definition_id) if inst.definition_id else None,
            "workflow": inst.definition_name, "version": inst.definition_version, "status": inst.status.value,
            "current_step": inst.current_step, "steps": inst.steps, "trigger": inst.trigger,
            "started_by_name": names.get(inst.started_by) if inst.started_by else None,
            "created_at": inst.created_at, "finished_at": inst.finished_at,
            "tasks": [task_out(db, t, names) for t in inst.tasks],
            "kind": inst.kind, "current_state": inst.current_state, "states": inst.states,
            "transitions": inst.transitions, "history": _history_out(db, inst.history),
            "available_transitions": available_transitions(db, inst, user_id) if user_id else []}


def _history_out(db: Session, history: list[dict[str, Any]]) -> list[dict[str, Any]]:
    ids = [uuid.UUID(h["by"]) for h in history if h.get("by")]
    names = {str(k): v for k, v in db.execute(select(User.id, User.full_name).where(User.id.in_(ids))).all()} if ids else {}
    return [{**h, "by_name": names.get(h.get("by") or "")} for h in history]


def open_tasks_for(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID, *, status: str = "pending") -> list[WorkflowTask]:
    cond = [WorkflowTask.tenant_id == tenant_id, WorkflowTask.assignee_id == user_id]
    service_id = db.info.get("service_id")
    service_scope = (Document.service_id.is_(None) if service_id is None else
                     or_(Document.service_id.is_(None), Document.service_id == service_id))
    if status == "pending":
        cond.append(WorkflowTask.status == TaskStatus.pending)
    else:
        cond.append(WorkflowTask.status != TaskStatus.pending)
    from app.security.doc_access import condition

    return list(db.scalars(select(WorkflowTask)
                           .join(WorkflowInstance, WorkflowInstance.id == WorkflowTask.instance_id)
                           .join(Document, Document.id == WorkflowInstance.document_id)
                           .where(and_(*cond), service_scope, condition(db))
                           .order_by(WorkflowTask.due_at.asc().nulls_last(), WorkflowTask.created_at.desc())
                           .limit(200)))


# ================================================================== automatic assignment (load balancing)
AUTO = -1  # WorkflowTask.step_index of a state-machine assignment


def _auto_assign_rule(db: Session, tenant_id: uuid.UUID, s: dict[str, Any]) -> dict[str, Any] | None:
    """{pool: [{kind, id}], strategy: least_loaded | round_robin, exclusive: bool, max_open: int | None}"""
    r = s.get("auto_assign")
    if not isinstance(r, dict) or not r.get("pool") or s.get("final"):
        return None
    pool = [_check_assignee(db, tenant_id, a, f"State {s.get('key')}: automatic assignment") for a in r["pool"][:20]]
    max_open = r.get("max_open")
    return {"pool": pool, "strategy": r.get("strategy") if r.get("strategy") in ("least_loaded", "round_robin") else "least_loaded",
            "exclusive": bool(r.get("exclusive")), "max_open": max(1, min(int(max_open), 1000)) if max_open else None}


def _open_load(db: Session, tenant_id: uuid.UUID, users: list[uuid.UUID]) -> dict[uuid.UUID, int]:
    from sqlalchemy import func

    rows = db.execute(select(WorkflowTask.assignee_id, func.count()).where(
        WorkflowTask.tenant_id == tenant_id, WorkflowTask.status == TaskStatus.pending, WorkflowTask.assignee_id.in_(users))
        .group_by(WorkflowTask.assignee_id)).all()
    load = {u: 0 for u in users}
    load.update({u: int(n) for u, n in rows})
    return load


def pick_assignee(db: Session, inst: WorkflowInstance, doc: Document, state: dict[str, Any]) -> uuid.UUID | None:
    """The pool member who can open the document and has the fewest open tasks (or the next one in turn)."""
    from app.models import TenantSetting
    from app.security import doc_access

    rule = state.get("auto_assign") or {}
    users: list[uuid.UUID] = []
    for a in rule.get("pool") or []:
        users += [u for u in resolve_assignees(db, inst.tenant_id, a) if u not in users]
    eligible = []
    for u in sorted(users, key=str):
        scope = doc_access.compute(db, inst.tenant_id, u)
        if db.scalar(select(Document.id).where(Document.id == doc.id, doc_access.condition(db, scope))):
            eligible.append(u)
    if not eligible:
        return None
    load = _open_load(db, inst.tenant_id, eligible)
    if rule.get("max_open"):
        eligible = [u for u in eligible if load[u] < rule["max_open"]]
        if not eligible:
            return None
    key = f"workflow.rr.{inst.definition_id}.{state['key']}"
    row = db.scalar(select(TenantSetting).where(TenantSetting.tenant_id == inst.tenant_id, TenantSetting.key == key))
    last = str(row.value) if row is not None else None
    if rule.get("strategy") == "round_robin":
        ids = [str(u) for u in eligible]
        nxt = eligible[(ids.index(last) + 1) % len(eligible)] if last in ids else eligible[0]
    else:  # least loaded; ties go to the one served least recently
        low = min(load[u] for u in eligible)
        tied = [u for u in eligible if load[u] == low]
        ids = [str(u) for u in tied]
        nxt = tied[(ids.index(last) + 1) % len(tied)] if last in ids else tied[0]
    if row is None:
        db.add(TenantSetting(tenant_id=inst.tenant_id, key=key, value=str(nxt)))
    else:
        row.value = str(nxt)
    return nxt


def _auto_assign(db: Session, inst: WorkflowInstance, doc: Document, state: dict[str, Any]) -> uuid.UUID | None:
    uid = pick_assignee(db, inst, doc, state)
    if uid is None:
        if not (inst.history and inst.history[-1].get("waiting_assignment")):
            inst.history = [*inst.history, {"state": state["key"], "state_name": state["name"], "waiting_assignment": True,
                                            "comment": "En attente d'affectation : personne de disponible dans le groupe", "at": datetime.now(UTC).isoformat()}]
        return None
    db.add(WorkflowTask(tenant_id=inst.tenant_id, instance_id=inst.id, step_index=AUTO, step_name=state["name"], assignee_id=uid,
                        status=TaskStatus.pending))
    inst.history = [*inst.history, {"state": state["key"], "state_name": state["name"], "assigned_to": str(uid),
                                    "comment": "Affecté automatiquement (équilibrage de charge)", "at": datetime.now(UTC).isoformat()}]
    notify(db, inst.tenant_id, [uid], kind="workflow_task", title=f"{doc.title} vous est affecté : {state['name']}",
           body=f"Circuit « {inst.definition_name} » — affectation automatique", link=f"/documents/{doc.id}")
    return uid


def _close_auto_tasks(db: Session, inst: WorkflowInstance, user_id: uuid.UUID | None) -> None:
    now = datetime.now(UTC)
    for t in db.scalars(select(WorkflowTask).where(WorkflowTask.instance_id == inst.id, WorkflowTask.step_index == AUTO,
                                                   WorkflowTask.status == TaskStatus.pending)):
        done_by_assignee = user_id is not None and t.assignee_id == user_id
        t.status = TaskStatus.approved if done_by_assignee else TaskStatus.cancelled
        t.decided_by, t.decided_at = user_id, now


def current_assignee(db: Session, inst: WorkflowInstance) -> uuid.UUID | None:
    return db.scalar(select(WorkflowTask.assignee_id).where(WorkflowTask.instance_id == inst.id, WorkflowTask.step_index == AUTO,
                                                            WorkflowTask.status == TaskStatus.pending).limit(1))


def assign_waiting(now: datetime | None = None) -> int:
    """Platform job: give a person to the documents waiting in a state with automatic assignment."""
    done = 0
    with session_scope(bypass_rls=True) as db:
        rows = db.execute(select(WorkflowInstance, Document).join(Document, Document.id == WorkflowInstance.document_id)
                          .where(WorkflowInstance.kind == "state_machine", WorkflowInstance.status == InstanceStatus.running)).all()
        for inst, doc in rows:
            state = _state(inst, inst.current_state)
            if not state.get("auto_assign") or current_assignee(db, inst):
                continue
            db.info["service_id"] = doc.service_id
            if _auto_assign(db, inst, doc, state):
                done += 1
    return done


# ================================================================== state machines (designer)
def validate_state_machine(db: Session, tenant_id: uuid.UUID, states: list[dict[str, Any]],
                           transitions: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    if len(states) < 2:
        raise ValidationFailed("A state machine needs at least two states", code="invalid_workflow")
    keys = [str(s.get("key") or "").strip() for s in states]
    if any(not k for k in keys) or len(set(keys)) != len(keys):
        raise ValidationFailed("Each state needs a unique key", code="invalid_workflow")
    if sum(1 for s in states if s.get("initial")) != 1:
        raise ValidationFailed("Exactly one state must be the initial state", code="invalid_workflow")
    if not any(s.get("final") for s in states):
        raise ValidationFailed("At least one state must be final", code="invalid_workflow")
    statuses = {"published", "pending_validation", "rejected", "archived"}
    out_states = []
    for s in states:
        status = s.get("document_status") or None
        if status and status not in statuses:
            raise ValidationFailed(f"State {s['key']}: invalid document status", code="invalid_workflow")
        out_states.append({"key": str(s["key"]).strip()[:60], "name": str(s.get("name") or s["key"])[:120],
                           "color": str(s.get("color") or "#64748b")[:20], "initial": bool(s.get("initial")),
                           "final": bool(s.get("final")), "outcome": s.get("outcome") if s.get("outcome") in ("approved", "rejected") else None,
                           "document_status": status, "x": float(s.get("x") or 0), "y": float(s.get("y") or 0),
                           "on_hold": bool(s.get("on_hold")) and not s.get("final"),
                           "mail_template": _mail_template(s.get("mail_template")),
                           # workflow step « traduire » : translations started when the state is reached
                           "translate_to": [x for x in (s.get("translate_to") or []) if isinstance(x, str) and len(x) <= 5][:5],
                           "auto_assign": _auto_assign_rule(db, tenant_id, s)})
    tkeys = set()
    out_t = []
    for t in transitions:
        key = str(t.get("key") or "").strip()
        if not key or key in tkeys:
            raise ValidationFailed("Each transition needs a unique key", code="invalid_workflow")
        tkeys.add(key)
        if t.get("from") not in keys or t.get("to") not in keys:
            raise ValidationFailed(f"Transition {key}: unknown state", code="invalid_workflow")
        if t.get("from") == t.get("to"):
            raise ValidationFailed(f"Transition {key}: a transition must change the state", code="invalid_workflow")
        conds = []
        for c in t.get("conditions") or []:
            if not isinstance(c, dict) or c.get("op") not in OPS or not c.get("field"):
                raise ValidationFailed(f"Transition {key}: invalid condition", code="invalid_workflow")
            conds.append({"field": str(c["field"])[:80], "op": c["op"], "value": c.get("value")})
        out_t.append({"key": key[:60], "name": str(t.get("name") or key)[:120], "from": t["from"], "to": t["to"],
                      "allowed": [_check_assignee(db, tenant_id, a, f"Transition {key}") for a in t.get("allowed") or []],
                      "notify": [_check_assignee(db, tenant_id, a, f"Transition {key}") for a in t.get("notify") or []],
                      "conditions": conds, "require_comment": bool(t.get("require_comment"))})
    finals = {s["key"] for s in out_states if s["final"]}
    for s in out_states:
        if not s["final"] and not any(t["from"] == s["key"] for t in out_t):
            raise ValidationFailed(f"State « {s['name']} » has no outgoing transition", code="invalid_workflow")
    if not finals:
        raise ValidationFailed("At least one state must be final", code="invalid_workflow")
    return out_states, out_t


def _metadata(db: Session, doc: Document) -> dict[str, Any]:
    return dict(db.execute(
        select(MetadataDefinition.technical_name, DocumentMetadataValue.value)
        .join(MetadataDefinition, MetadataDefinition.id == DocumentMetadataValue.definition_id)
        .where(DocumentMetadataValue.document_id == doc.id)).all())


def _state(inst: WorkflowInstance, key: str | None) -> dict[str, Any]:
    return next((s for s in inst.states if s["key"] == key), {"key": key, "name": key})


def can_use(db: Session, inst: WorkflowInstance, t: dict[str, Any], user_id: uuid.UUID) -> bool:
    rule = (_state(inst, t["from"]) or {}).get("auto_assign") or {}
    if rule.get("exclusive"):
        who = current_assignee(db, inst)
        if who is not None:  # the state's work is reserved to the person it was assigned to
            return who == user_id
    if not t.get("allowed"):
        return True  # anyone who can see and edit the document
    return any(user_id in resolve_assignees(db, inst.tenant_id, a) for a in t["allowed"])


def available_transitions(db: Session, inst: WorkflowInstance, user_id: uuid.UUID) -> list[dict[str, Any]]:
    if inst.kind != "state_machine" or inst.status != InstanceStatus.running:
        return []
    doc = db.get(Document, inst.document_id)
    meta = _metadata(db, doc) if doc else {}
    out = []
    for t in inst.transitions:
        if t["from"] != inst.current_state or not can_use(db, inst, t, user_id):
            continue
        blocked = [c for c in t.get("conditions") or [] if not condition_holds(meta.get(c["field"]), c["op"], c.get("value"))]
        out.append({"key": t["key"], "name": t["name"], "to": t["to"], "to_name": _state(inst, t["to"])["name"],
                    "require_comment": t.get("require_comment", False),
                    "blocked_by": [f"{c['field']} {c['op']} {c.get('value')}" for c in blocked]})
    return out


def _enter(db: Session, inst: WorkflowInstance, doc: Document, key: str, user_id: uuid.UUID | None,
           comment: str | None, via: str | None) -> None:
    state = _state(inst, key)
    _close_auto_tasks(db, inst, user_id)
    inst.current_state = key
    inst.history = [*inst.history, {"state": key, "state_name": state["name"], "transition": via, "by": str(user_id) if user_id else None,
                                    "comment": comment, "at": datetime.now(UTC).isoformat()}]
    if state.get("document_status"):
        doc.status = DocumentStatus(state["document_status"])
    if state.get("translate_to"):  # workflow step « traduire » : the translations start when the state is reached
        from app.services import translation_service

        langs = translation_service.request(db, doc, list(state["translate_to"]))
        db.info.setdefault("after_commit_translations", []).append((str(doc.tenant_id), str(doc.id), langs))
    from app.services.document_service import clear_reason, set_reason

    if state.get("on_hold"):
        set_reason(db, doc, "on_hold", comment, user_id)
    elif state.get("outcome") == "rejected" or state.get("document_status") == "rejected":
        set_reason(db, doc, "rejected", comment, user_id)
    elif doc.status_reason_kind:
        clear_reason(doc)  # moved on: the hold / rejection is over
    if state.get("final"):
        inst.status = InstanceStatus.rejected if state.get("outcome") == "rejected" else InstanceStatus.approved
        inst.finished_at = datetime.now(UTC)
        if inst.started_by:
            notify(db, inst.tenant_id, [inst.started_by], kind="workflow_result",
                   title=f"{inst.definition_name} : {doc.title} → {state['name']}", link=f"/documents/{doc.id}")
        return
    if state.get("auto_assign") and _auto_assign(db, inst, doc, state):
        return  # the assignee is notified; nobody else needs to be
    # tell the people who can act next
    targets: list[uuid.UUID] = []
    for t in inst.transitions:
        if t["from"] == key:
            for a in t.get("allowed") or []:
                targets += resolve_assignees(db, inst.tenant_id, a)
    if targets:
        notify(db, inst.tenant_id, targets, kind="workflow_task", title=f"{doc.title} : {state['name']}",
               body=f"Circuit « {inst.definition_name} » — une action est attendue", link="/tasks")


def start_state_machine(db: Session, doc: Document, definition: WorkflowDefinition, *, user_id: uuid.UUID | None,
                        trigger: str) -> WorkflowInstance:
    inst = WorkflowInstance(tenant_id=doc.tenant_id, definition_id=definition.id, definition_name=definition.name,
                            definition_version=definition.version, document_id=doc.id, steps=[], kind="state_machine",
                            states=definition.states, transitions=definition.transitions, history=[],
                            reject_document=definition.reject_document, started_by=user_id, trigger=trigger)
    db.add(inst)
    db.flush()
    initial = next(s["key"] for s in definition.states if s.get("initial"))
    _enter(db, inst, doc, initial, user_id, None, None)
    db.flush()
    return inst


def fire(db: Session, inst: WorkflowInstance, key: str, *, user_id: uuid.UUID, comment: str | None) -> WorkflowInstance:
    if inst.kind != "state_machine" or inst.status != InstanceStatus.running:
        raise Conflict("This workflow is not waiting for a transition", code="workflow_closed")
    t = next((x for x in inst.transitions if x["key"] == key and x["from"] == inst.current_state), None)
    if t is None:
        raise Conflict("This transition is not available from the current state", code="invalid_transition")
    if not can_use(db, inst, t, user_id):
        raise Forbidden("You are not allowed to perform this transition", code="transition_denied")
    doc = db.get(Document, inst.document_id)
    assert doc is not None
    meta = _metadata(db, doc)
    blocked = [c for c in t.get("conditions") or [] if not condition_holds(meta.get(c["field"]), c["op"], c.get("value"))]
    if blocked:
        raise ValidationFailed("Transition conditions are not met", code="transition_blocked",
                               details={"conditions": blocked})
    target = _state(inst, t["to"])
    needs_reason = target.get("on_hold") or target.get("outcome") == "rejected" or target.get("document_status") == "rejected"
    if (t.get("require_comment") or needs_reason) and not (comment or "").strip():
        raise ValidationFailed("A reason is required for this transition" if needs_reason else
                               "A comment is required for this transition", code="comment_required")
    _enter(db, inst, doc, t["to"], user_id, (comment or "").strip() or None, t["key"])
    for a in t.get("notify") or []:
        notify(db, inst.tenant_id, resolve_assignees(db, inst.tenant_id, a), kind="workflow_info",
               title=f"{doc.title} : {t['name']}", body=comment, link=f"/documents/{doc.id}")
    audit_service.record(db, action="workflow.transition", tenant_id=inst.tenant_id, actor_user_id=user_id,
                         resource_type="document", resource_id=doc.id,
                         details={"instance_id": str(inst.id), "transition": key, "to": t["to"], "comment": comment})
    db.flush()
    return inst
