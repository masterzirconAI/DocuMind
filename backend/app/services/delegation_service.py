"""Delegations to Victor: standing instructions set by a member (for himself) or by the administrator (for the
organisation). Victor understands the instruction, dispatches the work to the right AI (Lina, specialised agents,
document AI) and records every run in the processing history.

Triggers
* ``document_received`` — a document finished its processing (optionally of a given type / source);
* ``workflow_task``     — a workflow task waits for the rule's owner;
* ``daily``             — once a day (e.g. « résume les documents arrivés hier »).

Mode
* ``propose`` — Victor prepares the work; actions that change data wait for confirmation in the history;
* ``auto``    — the owner's standing consent: safe actions (tags, processing, starting a workflow) run directly.
  Workflow decisions (transitions) always wait for a human.

Rules live in ``tenant_settings`` (no schema change); runs are Victor conversations flagged with the rule id.
"""
from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import Forbidden, NotFound, ValidationFailed
from app.models import Document, LinaConversation, TenantSetting, User
from app.security import doc_access

log = logging.getLogger(__name__)

KEY = "victor.delegations"
TRIGGERS = ("document_received", "workflow_task", "daily")
AUTO_SAFE = {"add_tags", "process_documents", "start_workflow"}
MAX_RULES_PER_USER = 20


def _rows(db: Session, tenant_id: uuid.UUID) -> list[dict[str, Any]]:
    v = db.scalar(select(TenantSetting.value).where(TenantSetting.tenant_id == tenant_id, TenantSetting.key == KEY))
    return [dict(r) for r in v] if isinstance(v, list) else []


def _save(db: Session, tenant_id: uuid.UUID, rows: list[dict[str, Any]]) -> None:
    row = db.scalar(select(TenantSetting).where(TenantSetting.tenant_id == tenant_id, TenantSetting.key == KEY))
    if row is None:
        db.add(TenantSetting(tenant_id=tenant_id, key=KEY, value=rows))
    else:
        row.value = rows
    db.flush()


def visible(db: Session, principal: Any) -> list[dict[str, Any]]:
    admin = "tenant_settings:administer" in principal.permissions
    return [r for r in _rows(db, principal.tenant_id) if r.get("owner_id") == str(principal.user.id) or (admin and r.get("scope") == "organisation")]


def _clean(body: dict[str, Any], principal: Any) -> dict[str, Any]:
    trigger = body.get("trigger")
    if trigger not in TRIGGERS:
        raise ValidationFailed("Déclencheur inconnu")
    instruction = str(body.get("instruction") or "").strip()
    if len(instruction) < 5:
        raise ValidationFailed("Décrivez la tâche à déléguer")
    scope = body.get("scope") or "user"
    if scope == "organisation" and "tenant_settings:administer" not in principal.permissions:
        raise Forbidden("Seul un administrateur crée une délégation pour toute l'organisation")
    mode = body.get("mode") if body.get("mode") in ("propose", "auto") else "propose"
    filters = body.get("filters") or {}
    return {"name": str(body.get("name") or instruction[:60])[:120], "trigger": trigger, "instruction": instruction[:2000],
            "assignee": str(body.get("assignee") or "victor")[:60], "mode": mode, "scope": scope,
            "enabled": bool(body.get("enabled", True)),
            "filters": {k: str(v)[:80] for k, v in filters.items() if k in ("document_type_id", "source") and v},
            "daily_hour": max(0, min(int(body.get("daily_hour") or 7), 23))}


def create(db: Session, principal: Any, body: dict[str, Any]) -> dict[str, Any]:
    rows = _rows(db, principal.tenant_id)
    if sum(1 for r in rows if r.get("owner_id") == str(principal.user.id)) >= MAX_RULES_PER_USER:
        raise ValidationFailed(f"{MAX_RULES_PER_USER} délégations au maximum par personne")
    rule = {**_clean(body, principal), "id": uuid.uuid4().hex[:12], "owner_id": str(principal.user.id),
            "created_at": datetime.now(UTC).isoformat(), "runs": 0, "last_run_at": None,
            "last_checked_at": datetime.now(UTC).isoformat()}
    _save(db, principal.tenant_id, [*rows, rule])
    return rule


def update(db: Session, principal: Any, rule_id: str, body: dict[str, Any]) -> dict[str, Any]:
    rows = _rows(db, principal.tenant_id)
    rule = next((r for r in visible(db, principal) if r["id"] == rule_id), None)
    if rule is None:
        raise NotFound("Délégation introuvable")
    merged = {**rule, **_clean({**rule, **body}, principal)}
    _save(db, principal.tenant_id, [merged if r["id"] == rule_id else r for r in rows])
    return merged


def delete(db: Session, principal: Any, rule_id: str) -> None:
    if not any(r["id"] == rule_id for r in visible(db, principal)):
        raise NotFound("Délégation introuvable")
    _save(db, principal.tenant_id, [r for r in _rows(db, principal.tenant_id) if r["id"] != rule_id])


def _touch(db: Session, tenant_id: uuid.UUID, rule_id: str, **changes: Any) -> None:
    rows = _rows(db, tenant_id)
    _save(db, tenant_id, [{**r, **changes} if r["id"] == rule_id else r for r in rows])


def _principal(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID) -> SimpleNamespace | None:
    from app.security.context import load_permissions

    user = db.get(User, user_id)
    if user is None or not user.is_active:
        return None
    return SimpleNamespace(tenant_id=tenant_id, permissions=load_permissions(db, tenant_id, user_id),
                           user=SimpleNamespace(id=user.id, full_name=user.full_name, email=user.email))


def run(db: Session, tenant_id: uuid.UUID, rule: dict[str, Any], *, event: str, context: dict[str, Any] | None = None,
        detail: str = "") -> uuid.UUID | None:
    """One delegated run: a Victor conversation with the instruction, then auto-confirmation of safe actions."""
    from app.services import victor_service
    from app.services.license_service import module_enabled

    if not module_enabled(db, tenant_id, "victor"):
        return None
    principal = _principal(db, tenant_id, uuid.UUID(rule["owner_id"]))
    if principal is None or "ai_assistant:read" not in principal.permissions:
        return None
    doc_access.set_scope(db, doc_access.compute(db, tenant_id, principal.user.id))
    conv = LinaConversation(tenant_id=tenant_id, user_id=principal.user.id, title=f"⚙ {rule['name']}"[:200],
                            scope={"assistant": "victor", "delegation": rule["id"], "delegation_name": rule["name"],
                                   "trigger": event, "mode": rule["mode"]})
    db.add(conv)
    db.flush()
    text = rule["instruction"]
    if rule.get("assignee") and rule["assignee"] != "victor":
        text += f"\n(Confie le travail à l'agent « {rule['assignee']} » avec l'outil delegate.)"
    if detail:
        text += f"\n{detail}"
    try:
        reply = victor_service.ask(db, principal, conv, text, context)
    except Exception as exc:  # noqa: BLE001 - one failing run must not stop the others
        log.warning("delegation_run_failed", extra={"rule": rule["id"], "error": str(exc)[:200]})
        conv.scope = {**conv.scope, "error": str(exc)[:300]}
        _touch(db, tenant_id, rule["id"], last_run_at=datetime.now(UTC).isoformat(), runs=int(rule.get("runs", 0)) + 1,
               last_error=str(exc)[:300])
        return conv.id
    if rule["mode"] == "auto":
        for p in list(reply.meta.get("pending_actions") or []):
            if p["tool"] in AUTO_SAFE and p["status"] == "pending":
                victor_service.resolve_action(db, principal, reply, p["id"], True)
    _touch(db, tenant_id, rule["id"], last_run_at=datetime.now(UTC).isoformat(), runs=int(rule.get("runs", 0)) + 1, last_error=None)
    return conv.id


# ------------------------------------------------------------------ triggers
def on_document_processed(tenant_id: uuid.UUID, document_id: uuid.UUID) -> int:
    """Called once a document finished its pipeline (after commit)."""
    from app.database.session import session_scope
    from app.services.auto_processing import source_of

    done = 0
    with session_scope(tenant_id=tenant_id) as db:
        rules = [r for r in _rows(db, tenant_id) if r.get("enabled") and r["trigger"] == "document_received"]
        if not rules:
            return 0
        doc = db.get(Document, document_id)
        if doc is None or doc.deleted_at is not None:
            return 0
        for rule in rules:
            f = rule.get("filters") or {}
            if f.get("document_type_id") and str(doc.document_type_id) != f["document_type_id"]:
                continue
            if f.get("source") and source_of(doc) != f["source"]:
                continue
            if rule["scope"] == "user" and str(doc.owner_id) != rule["owner_id"]:
                continue
            ctx = {"module": "Réception de documents", "label": doc.title, "entity_type": "document", "entity_id": str(doc.id)}
            if run(db, tenant_id, rule, event="document_received", context=ctx):
                done += 1
    return done


def sweep() -> dict[str, int]:
    """Every 10 minutes: new workflow tasks for rule owners, and daily rules."""
    from app.database.session import session_scope
    from app.models import WorkflowTask
    from app.models.workflow import TaskStatus

    runs = 0
    with session_scope(bypass_rls=True) as db:
        tenants = [t for t, v in db.execute(select(TenantSetting.tenant_id, TenantSetting.value).where(TenantSetting.key == KEY))
                   if isinstance(v, list) and any(r.get("enabled") and r.get("trigger") in ("workflow_task", "daily") for r in v)]
    now = datetime.now(UTC)
    for tid in tenants:
        with session_scope(tenant_id=tid) as db:
            for rule in _rows(db, tid):
                if not rule.get("enabled"):
                    continue
                if rule["trigger"] == "workflow_task":
                    since = datetime.fromisoformat(rule.get("last_checked_at") or now.isoformat())
                    tasks = db.scalars(select(WorkflowTask).where(
                        WorkflowTask.tenant_id == tid, WorkflowTask.assignee_id == uuid.UUID(rule["owner_id"]),
                        WorkflowTask.status == TaskStatus.pending, WorkflowTask.created_at > since).limit(20)).all()
                    _touch(db, tid, rule["id"], last_checked_at=now.isoformat())
                    for task in tasks:
                        inst = task.instance
                        doc = db.get(Document, inst.document_id)
                        ctx = {"module": "Mes tâches", "label": f"{inst.definition_name} · {task.step_name}" + (f" · {doc.title}" if doc else ""),
                               "entity_type": "document", "entity_id": str(inst.document_id)}
                        if run(db, tid, {**rule, **next((r for r in _rows(db, tid) if r["id"] == rule["id"]), {})},
                               event="workflow_task", context=ctx, detail=f"Tâche : {task.step_name} ({inst.definition_name})."):
                            runs += 1
                elif rule["trigger"] == "daily":
                    last = datetime.fromisoformat(rule["last_run_at"]) if rule.get("last_run_at") else None
                    due = now.replace(hour=int(rule.get("daily_hour", 7)), minute=0, second=0, microsecond=0)
                    if now >= due and (last is None or last < due):
                        if run(db, tid, rule, event="daily", context={"module": "Délégation quotidienne"},
                               detail=f"Date du jour : {now.date().isoformat()} ; veille : {(now - timedelta(days=1)).date().isoformat()}."):
                            runs += 1
    return {"runs": runs}


# ------------------------------------------------------------------ history
def history(db: Session, principal: Any, *, scope: str = "me", delegation: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
    """Processing history: every Victor run (asked or delegated) with what was done, proposed, confirmed or refused."""
    from app.models import LinaMessage

    q = select(LinaConversation).where(LinaConversation.tenant_id == principal.tenant_id,
                                       LinaConversation.scope["assistant"].astext == "victor")
    if scope != "all":
        q = q.where(LinaConversation.user_id == principal.user.id)
    if delegation:
        q = q.where(LinaConversation.scope["delegation"].astext == delegation)
    convs = db.scalars(q.order_by(LinaConversation.updated_at.desc()).limit(limit)).all()
    users = {u.id: u.full_name for u in db.scalars(select(User).where(User.id.in_({c.user_id for c in convs})))} if convs else {}
    out = []
    for c in convs:
        msgs = db.scalars(select(LinaMessage).where(LinaMessage.conversation_id == c.id).order_by(LinaMessage.created_at)).all()
        actions, pending, agents, exchanges = [], [], set(), []
        for m in msgs:
            if m.role != "assistant":
                continue
            for a in m.meta.get("actions") or []:
                actions.append({"tool": a.get("tool"), "ok": not a.get("error")})
                if a.get("tool") in ("delegate",) and isinstance(a.get("result"), dict):
                    agents.add(a["result"].get("by"))
                    exchanges.append({"agent": a["result"].get("by"), "link": a["result"].get("conversation_link")})
                if a.get("tool") in ("ask_documents", "summarize_document"):
                    agents.add("Lina")
            for p in m.meta.get("pending_actions") or []:
                pending.append({"label": p.get("label"), "status": p.get("status"), "message_id": str(m.id), "id": p.get("id"), "tool": p.get("tool")})
        last = next((m for m in reversed(msgs) if m.role == "assistant"), None)
        first = next((m for m in msgs if m.role == "user"), None)
        s = c.scope or {}
        status = "error" if s.get("error") else "waiting" if any(p["status"] == "pending" for p in pending) else "done"
        out.append({"conversation_id": str(c.id), "title": c.title, "user": users.get(c.user_id), "at": c.updated_at,
                    "origin": "delegation" if s.get("delegation") else "asked", "delegation": s.get("delegation_name"),
                    "trigger": s.get("trigger"), "request": (first.content if first else "")[:300],
                    "answer": (last.content if last else "")[:500], "actions": actions, "pending": pending,
                    "agents": sorted(a for a in agents if a), "exchanges": exchanges, "status": status, "error": s.get("error")})
    return out
