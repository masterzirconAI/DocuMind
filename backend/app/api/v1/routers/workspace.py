"""Processing workspace (OnBase / M-Files style): workflow queues, workflow state per document, and an
explanation of who can access a document and why. Read-only aggregation over existing data."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.errors import NotFound
from app.database.session import get_db
from app.models import (
    Document,
    DocumentType,
    ExternalShare,
    Group,
    GroupMember,
    Role,
    User,
    UserRole,
    WorkflowInstance,
    WorkflowTask,
)
from app.models.ged import DocumentStatus
from app.models.workflow import InstanceStatus, TaskStatus
from app.repositories.base import get_owned
from app.schemas.ged import DocumentOut
from app.security import doc_access
from app.security.context import Principal, require

router = APIRouter(prefix="/workspace", tags=["Workspace"])


def _service_scope(db: Session) -> Any:
    sid = db.info.get("service_id")
    return Document.service_id.is_(None) if sid is None else or_(Document.service_id.is_(None), Document.service_id == sid)


def _assigned_count(db: Session, p: Principal) -> int:
    from app.models import Assignment

    return db.scalar(select(func.count()).select_from(Assignment).where(
        Assignment.tenant_id == p.tenant_id, Assignment.assignee_user_id == p.user.id, Assignment.status == "open")) or 0


def _state_of(inst: WorkflowInstance) -> tuple[str, str, str | None]:
    """(state key, label, colour) of a running instance, whatever its kind."""
    if inst.kind == "state_machine" and inst.current_state:
        st = next((s for s in inst.states or [] if s.get("key") == inst.current_state), None)
        return inst.current_state, (st or {}).get("name") or inst.current_state, (st or {}).get("color")
    steps = inst.steps or []
    name = steps[inst.current_step].get("name") if 0 <= inst.current_step < len(steps) else None
    return f"step:{inst.current_step}", name or f"Étape {inst.current_step + 1}", None


def _running(db: Session, p: Principal) -> list[tuple[WorkflowInstance, Document]]:
    return list(db.execute(
        select(WorkflowInstance, Document).join(Document, Document.id == WorkflowInstance.document_id)
        .where(WorkflowInstance.tenant_id == p.tenant_id, WorkflowInstance.status == InstanceStatus.running,
               Document.deleted_at.is_(None), _service_scope(db), doc_access.condition(db))
        .order_by(WorkflowInstance.created_at.desc()).limit(5000)).tuples().all())


@router.get("/queues")
def queues(p: Principal = Depends(require("document:read")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    """Navigation counters: personal baskets, and one queue per workflow state (like OnBase queues)."""
    rows = _running(db, p) if p.can("workflow:read") else []
    my_tasks = {t.instance_id for t in db.scalars(select(WorkflowTask).where(
        WorkflowTask.tenant_id == p.tenant_id, WorkflowTask.assignee_id == p.user.id, WorkflowTask.status == TaskStatus.pending))}
    groups: dict[str, dict[str, Any]] = {}
    for inst, _doc in rows:
        wkey = str(inst.definition_id or inst.definition_name)
        g = groups.setdefault(wkey, {"workflow_key": wkey, "workflow": inst.definition_name, "kind": inst.kind, "count": 0, "states": {}})
        skey, label, color = _state_of(inst)
        order = next((n for n, x in enumerate(inst.states or []) if x.get("key") == skey), inst.current_step or 0) if inst.kind == "state_machine" else (inst.current_step or 0)
        st = g["states"].setdefault(skey, {"state": skey, "label": label, "color": color, "count": 0, "mine": 0, "order": order})
        st["count"] += 1
        g["count"] += 1
        if inst.id in my_tasks:
            st["mine"] += 1
    base = select(func.count(Document.id)).where(Document.tenant_id == p.tenant_id, Document.deleted_at.is_(None),
                                                 _service_scope(db), doc_access.condition(db))
    from app.services import auto_processing

    pending = None
    if auto_processing.config(db, p.tenant_id)["enabled"]:
        pending = db.scalar(base.where(Document.id.in_(auto_processing.held_query(p.tenant_id).with_only_columns(Document.id))))
    return {
        "baskets": {
            "assigned": _assigned_count(db, p),
            "pending_processing": pending,
            "my_tasks": len(my_tasks),
            "to_validate": db.scalar(base.where(Document.status == DocumentStatus.pending_validation)) or 0 if p.can("document:validate") else None,
            "attention": db.scalar(base.where(or_(Document.status == DocumentStatus.rejected, Document.on_hold.is_(True)))) or 0,
            "mine": db.scalar(base.where(Document.owner_id == p.user.id)) or 0,
            "checked_out": db.scalar(base.where(Document.checked_out_by == p.user.id)) or 0,
        },
        "workflows": [{**g, "states": sorted(g["states"].values(), key=lambda s: (s["order"], s["label"]))} for g in groups.values()],
    }


@router.get("/queues/documents")
def queue_documents(workflow: str, state: str | None = None, mine: bool = False, page: int = Query(1, ge=1),
                    page_size: int = Query(50, ge=1, le=200), p: Principal = Depends(require("document:read", "workflow:read")),
                    db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    rows = [(i, d) for i, d in _running(db, p) if str(i.definition_id or i.definition_name) == workflow and (state is None or _state_of(i)[0] == state)]
    if mine:
        mine_ids = {t.instance_id for t in db.scalars(select(WorkflowTask).where(
            WorkflowTask.tenant_id == p.tenant_id, WorkflowTask.assignee_id == p.user.id, WorkflowTask.status == TaskStatus.pending))}
        rows = [(i, d) for i, d in rows if i.id in mine_ids]
    chunk = rows[(page - 1) * page_size: page * page_size]
    return {"items": [DocumentOut.model_validate(d).model_dump(mode="json") for _, d in chunk], "total": len(rows), "page": page, "page_size": page_size}


@router.get("/baskets/{basket}/documents")
def basket_documents(basket: str, page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=200),
                     p: Principal = Depends(require("document:read")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    """Personal baskets that the generic document filters cannot express (my workflow tasks, my check-outs)."""
    q = select(Document).where(Document.tenant_id == p.tenant_id, Document.deleted_at.is_(None), _service_scope(db), doc_access.condition(db))
    if basket == "my_tasks":
        inst_ids = select(WorkflowTask.instance_id).where(WorkflowTask.tenant_id == p.tenant_id, WorkflowTask.assignee_id == p.user.id,
                                                          WorkflowTask.status == TaskStatus.pending)
        doc_ids = select(WorkflowInstance.document_id).where(WorkflowInstance.id.in_(inst_ids))
        q = q.where(Document.id.in_(doc_ids))
    elif basket == "pending_processing":
        from app.services.auto_processing import held_query

        q = q.where(Document.id.in_(held_query(p.tenant_id).with_only_columns(Document.id)))
    elif basket == "assigned":
        from app.models import Assignment

        ids = {i for row in db.scalars(select(Assignment.document_ids).where(
            Assignment.tenant_id == p.tenant_id, Assignment.assignee_user_id == p.user.id, Assignment.status == "open")) for i in row}
        q = q.where(Document.id.in_([uuid.UUID(i) for i in ids] or [uuid.uuid4()]))
    elif basket == "checked_out":
        q = q.where(Document.checked_out_by == p.user.id)
    else:
        raise NotFound("Corbeille inconnue")
    total = db.scalar(select(func.count()).select_from(q.subquery())) or 0
    docs = db.scalars(q.order_by(Document.updated_at.desc()).offset((page - 1) * page_size).limit(page_size)).all()
    return {"items": [DocumentOut.model_validate(d).model_dump(mode="json") for d in docs], "total": total, "page": page, "page_size": page_size}


class StatesIn(BaseModel):
    ids: list[uuid.UUID] = Field(default_factory=list, max_length=200)


@router.post("/states")
def states(body: StatesIn, p: Principal = Depends(require("document:read")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    """Workflow state of each listed document (latest running instance), for the list's « État » column."""
    if not body.ids or not p.can("workflow:read"):
        return {}
    insts = db.scalars(select(WorkflowInstance).join(Document, Document.id == WorkflowInstance.document_id).where(
        WorkflowInstance.tenant_id == p.tenant_id, WorkflowInstance.document_id.in_(body.ids), doc_access.condition(db))
        .order_by(WorkflowInstance.created_at.desc()))
    pending: dict[uuid.UUID, list[WorkflowTask]] = {}
    for t in db.scalars(select(WorkflowTask).where(WorkflowTask.tenant_id == p.tenant_id, WorkflowTask.status == TaskStatus.pending,
                                                   WorkflowTask.instance_id.in_(select(WorkflowInstance.id).where(WorkflowInstance.document_id.in_(body.ids))))):
        pending.setdefault(t.instance_id, []).append(t)
    names = dict(db.execute(select(User.id, User.full_name).where(User.id.in_({t.assignee_id for ts in pending.values() for t in ts if t.assignee_id}))).tuples().all()) if pending else {}
    now = datetime.now(UTC)
    out: dict[str, Any] = {}
    for i in insts:
        k = str(i.document_id)
        if k in out and out[k]["status"] == "running":
            continue
        skey, label, color = _state_of(i) if i.status == InstanceStatus.running else ("", i.status.value, None)
        ts = pending.get(i.id, [])
        due = min((t.due_at for t in ts if t.due_at), default=None)
        out[k] = {"workflow": i.definition_name, "status": i.status.value, "state": skey, "label": label, "color": color,
                  "assignees": sorted({names.get(t.assignee_id, "") for t in ts if t.assignee_id} - {""}),
                  "mine": any(t.assignee_id == p.user.id for t in ts), "due_at": due, "overdue": bool(due and due < now)}
    return out


@router.get("/documents/{document_id}/access")
def access(document_id: uuid.UUID, p: Principal = Depends(require("document:read")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    """Who can open this document and why (roles, security groups, owner, external links), plus my own rights."""
    doc = get_owned(db, Document, p.tenant_id, document_id, label="Document")
    type_name = db.scalar(select(DocumentType.name).where(DocumentType.id == doc.document_type_id)) if doc.document_type_id else None
    key = str(doc.document_type_id) if doc.document_type_id else doc_access.UNCLASSIFIED

    def covers(scope: list | None) -> bool:
        return scope is None or key in {str(x) for x in scope}

    roles_out = []
    for r in db.scalars(select(Role).where(Role.tenant_id == p.tenant_id).order_by(Role.name)):
        perms = {rp.permission_code for rp in r.permissions}
        if "document:read" not in perms or not covers(r.document_type_scope):
            continue
        members = db.scalar(select(func.count(UserRole.id)).where(UserRole.role_id == r.id)) or 0
        roles_out.append({"name": r.name, "code": r.code, "members": members, "scope": "all" if r.document_type_scope is None else "type",
                          "rights": [x for x in ("read", "update", "download", "share", "delete", "approve") if f"document:{x}" in perms]})
    groups_out = []
    for g in db.scalars(select(Group).where(Group.tenant_id == p.tenant_id).order_by(Group.name)):
        if g.document_type_scope and key in {str(x) for x in g.document_type_scope}:
            members = db.scalar(select(func.count(GroupMember.id)).where(GroupMember.group_id == g.id)) or 0
            groups_out.append({"name": g.name, "members": members})
    now = datetime.now(UTC)
    shares = [{"recipient": s.recipient_name or s.recipient_email, "expires_at": s.expires_at, "allow_download": s.allow_download,
               "password": bool(s.password_hash)}
              for s in db.scalars(select(ExternalShare).where(ExternalShare.tenant_id == p.tenant_id, ExternalShare.revoked_at.is_(None),
                                                              ExternalShare.expires_at > now, ExternalShare.mode == "documents"))
              if str(doc.id) in [str(x) for x in s.document_ids or []]]
    users = dict(db.execute(select(User.id, User.full_name).where(User.id.in_([x for x in (doc.owner_id, doc.checked_out_by) if x]))).tuples().all())
    return {
        "document_type": type_name or "Non classé",
        "service_restricted": doc.service_id is not None,
        "owner": users.get(doc.owner_id) if doc.owner_id else None,
        "checked_out_by": users.get(doc.checked_out_by) if doc.checked_out_by else None,
        "legal_hold": doc.legal_hold, "on_hold": doc.on_hold,
        "roles": roles_out, "groups": groups_out, "external_shares": shares,
        "me": {k: p.can(f"document:{k}") for k in ("read", "update", "download", "share", "delete", "approve", "validate")},
    }
