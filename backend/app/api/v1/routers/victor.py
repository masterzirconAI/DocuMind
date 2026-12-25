"""Victor API: orchestrator assistant (search, filters, reports) acting with the caller's rights."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.providers import AIProviderError
from app.core.errors import Conflict, ValidationFailed
from app.database.session import get_db
from app.models import LinaConversation
from app.security.context import Principal, require
from app.services import ai_service, lina_service, victor_service
from app.services.license_service import require_module

router = APIRouter(prefix="/victor", tags=["Victor"])
VICTOR = {"assistant": "victor"}


class VictorContext(BaseModel):
    """Where Victor was launched from: the module, and the selected item(s) if any."""
    module: str | None = Field(default=None, max_length=80)
    path: str | None = Field(default=None, max_length=200)
    label: str | None = Field(default=None, max_length=200)
    entity_type: str | None = Field(default=None, max_length=30)
    entity_id: str | None = Field(default=None, max_length=60)
    entity_ids: list[str] = Field(default_factory=list, max_length=50)


class AskIn(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    conversation_id: uuid.UUID | None = None
    context: VictorContext | None = None


@router.get("/conversations")
def conversations(p: Principal = Depends(require("ai_assistant:read")), db: Session = Depends(get_db, scope="function")) -> list[dict[str, Any]]:
    rows = db.scalars(select(LinaConversation).where(LinaConversation.tenant_id == p.tenant_id,
                                                     LinaConversation.user_id == p.user.id,
                                                     LinaConversation.scope["assistant"].astext == "victor")
                      .order_by(LinaConversation.updated_at.desc()).limit(100))
    return [lina_service.conversation_out(c) for c in rows]


@router.get("/conversations/{conversation_id}")
def conversation(conversation_id: uuid.UUID, p: Principal = Depends(require("ai_assistant:read")),
                 db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    conv = lina_service.get_conversation(db, p.tenant_id, p.user.id, conversation_id)
    return lina_service.conversation_out(conv, with_messages=True)


@router.post("/ask", dependencies=[Depends(require_module("victor"))])
def ask(body: AskIn, p: Principal = Depends(require("ai_assistant:read")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    if ai_service.active_provider(db, p.tenant_id) is None:
        raise Conflict("Victor needs an AI provider: configure one in Administration → Intelligence IA",
                       code="ai_not_configured")
    if body.conversation_id:
        conv = lina_service.get_conversation(db, p.tenant_id, p.user.id, body.conversation_id)
    else:
        conv = LinaConversation(tenant_id=p.tenant_id, user_id=p.user.id, title="Nouvelle conversation", scope=VICTOR)
        db.add(conv)
        db.flush()
    try:
        reply = victor_service.ask(db, p, conv, body.message, body.context.model_dump(exclude_none=True) if body.context else None)
    except AIProviderError as exc:
        db.commit()
        raise ValidationFailed(f"The AI provider did not answer: {exc}", code="ai_provider_error") from exc
    p.audit(db, "victor.asked", resource_type="assistant_conversation", resource_id=conv.id,
            details={"actions": [a["tool"] for a in reply.meta.get("actions", [])]})
    db.commit()
    db.refresh(conv)
    return {"conversation": lina_service.conversation_out(conv), "message": lina_service.message_out(reply)}


@router.post("/ask/stream", dependencies=[Depends(require_module("victor"))])
def ask_stream(body: AskIn, p: Principal = Depends(require("ai_assistant:read")), db: Session = Depends(get_db, scope="function")) -> Any:
    """Victor's actions arrive as they happen (server-sent events: meta, thinking, step…, done | error)."""
    from types import SimpleNamespace

    from fastapi.responses import StreamingResponse

    from app.api.v1.routers.lina import sse
    from app.database.session import session_scope
    from app.security import doc_access
    from app.services import audit_service

    if ai_service.active_provider(db, p.tenant_id) is None:
        raise Conflict("Victor needs an AI provider: configure one in Administration → Intelligence IA",
                       code="ai_not_configured")
    if body.conversation_id:
        conv_id = lina_service.get_conversation(db, p.tenant_id, p.user.id, body.conversation_id).id
    else:
        conv = LinaConversation(tenant_id=p.tenant_id, user_id=p.user.id, title="Nouvelle conversation", scope=VICTOR)
        db.add(conv)
        db.flush()
        conv_id = conv.id
    db.commit()
    # the generator runs after the request session: carry only plain values (never ORM objects)
    principal = SimpleNamespace(tenant_id=p.tenant_id, permissions=set(p.permissions),
                                user=SimpleNamespace(id=p.user.id, full_name=p.user.full_name, email=p.user.email))
    scope = doc_access.current(db)

    def events():  # type: ignore[no-untyped-def]
        yield sse("meta", {"conversation_id": str(conv_id)})
        try:
            with session_scope(tenant_id=principal.tenant_id) as s:
                doc_access.set_scope(s, scope)
                conversation = s.get(LinaConversation, conv_id)
                reply = None
                ctx = body.context.model_dump(exclude_none=True) if body.context else None
                for kind, payload in victor_service.ask_iter(s, principal, conversation, body.message, ctx):
                    if kind == "thinking":
                        yield sse("thinking", {"step": payload})
                    elif kind == "step":
                        yield sse("step", payload)
                    elif kind == "pending":
                        yield sse("pending", payload)
                    else:
                        reply = payload
                audit_service.record(s, action="victor.asked", tenant_id=principal.tenant_id, actor_user_id=principal.user.id,
                                     actor_email=principal.user.email, resource_type="assistant_conversation",
                                     resource_id=conv_id, details={"actions": [a["tool"] for a in reply.meta.get("actions", [])],
                                                                   "streamed": True})
                s.flush()
                out = {"conversation": lina_service.conversation_out(conversation), "message": lina_service.message_out(reply)}
            yield sse("done", out)
        except AIProviderError as exc:
            yield sse("error", {"message": f"The AI provider did not answer: {exc}"})

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


class ResolveIn(BaseModel):
    approve: bool


@router.post("/messages/{message_id}/actions/{action_id}", dependencies=[Depends(require_module("victor"))])
def resolve_action(message_id: uuid.UUID, action_id: str, body: ResolveIn, p: Principal = Depends(require("ai_assistant:read")),
                   db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    """Confirm or refuse an action Victor proposed. It runs with the user's permissions at this moment."""
    from app.core.errors import NotFound
    from app.models import LinaMessage

    msg = db.get(LinaMessage, message_id)
    conv = db.get(LinaConversation, msg.conversation_id) if msg else None
    if msg is None or conv is None or conv.tenant_id != p.tenant_id or conv.user_id != p.user.id or (conv.scope or {}).get("assistant") != "victor":
        raise NotFound("Message introuvable")
    action = victor_service.resolve_action(db, p, msg, action_id, body.approve)
    p.audit(db, "victor.action", resource_type="assistant_conversation", resource_id=conv.id,
            details={"tool": action["tool"], "status": action["status"]})
    db.commit()
    return action


# ------------------------------------------------------------------ delegations & processing history
class DelegationIn(BaseModel):
    name: str | None = Field(default=None, max_length=120)
    trigger: str = Field(pattern="^(document_received|workflow_task|daily)$")
    instruction: str = Field(min_length=5, max_length=2000)
    assignee: str = Field(default="victor", max_length=60)
    mode: str = Field(default="propose", pattern="^(propose|auto)$")
    scope: str = Field(default="user", pattern="^(user|organisation)$")
    enabled: bool = True
    filters: dict[str, str] = Field(default_factory=dict)
    daily_hour: int = Field(default=7, ge=0, le=23)


@router.get("/delegations")
def list_delegations(p: Principal = Depends(require("ai_assistant:read")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    from app.services import delegation_service as ds
    from app.services.victor_tools import t_list_agents

    try:
        agents = t_list_agents(db, p, {})["agents"]
    except Exception:  # noqa: BLE001 - the AI module may be off
        agents = []
    return {"delegations": ds.visible(db, p), "agents": agents, "can_organisation": p.can("tenant_settings:administer")}


@router.post("/delegations", status_code=201, dependencies=[Depends(require_module("victor"))])
def create_delegation(body: DelegationIn, p: Principal = Depends(require("ai_assistant:read")),
                      db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    from app.services import delegation_service as ds

    rule = ds.create(db, p, body.model_dump())
    p.audit(db, "victor.delegation_create", resource_type="delegation", details={"id": rule["id"], "trigger": rule["trigger"], "scope": rule["scope"]})
    db.commit()
    return rule


@router.put("/delegations/{rule_id}")
def update_delegation(rule_id: str, body: DelegationIn, p: Principal = Depends(require("ai_assistant:read")),
                      db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    from app.services import delegation_service as ds

    rule = ds.update(db, p, rule_id, body.model_dump())
    db.commit()
    return rule


@router.delete("/delegations/{rule_id}", status_code=204)
def delete_delegation(rule_id: str, p: Principal = Depends(require("ai_assistant:read")), db: Session = Depends(get_db, scope="function")) -> None:
    from app.services import delegation_service as ds

    ds.delete(db, p, rule_id)
    p.audit(db, "victor.delegation_delete", resource_type="delegation", details={"id": rule_id})
    db.commit()


@router.post("/delegations/{rule_id}/run", dependencies=[Depends(require_module("victor"))])
def run_delegation(rule_id: str, p: Principal = Depends(require("ai_assistant:read")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    """Try a delegation now (as its owner)."""
    from app.core.errors import NotFound
    from app.services import delegation_service as ds

    rule = next((r for r in ds.visible(db, p) if r["id"] == rule_id), None)
    if rule is None:
        raise NotFound("Délégation introuvable")
    if ai_service.active_provider(db, p.tenant_id) is None:
        raise Conflict("Victor needs an AI provider", code="ai_not_configured")
    conv_id = ds.run(db, p.tenant_id, rule, event="manual", context={"module": "Délégation (essai)"})
    db.commit()
    return {"conversation_id": str(conv_id) if conv_id else None}


@router.get("/history")
def processing_history(scope: str = "me", delegation: str | None = None, p: Principal = Depends(require("ai_assistant:read")),
                       db: Session = Depends(get_db, scope="function")) -> list[dict[str, Any]]:
    """What Victor did, proposed, and what was confirmed — for me, or for the whole organisation (auditors / admins)."""
    from app.services import delegation_service as ds

    if scope == "all" and not (p.can("audit:read") or p.can("tenant_settings:administer")):
        scope = "me"
    return ds.history(db, p, scope=scope, delegation=delegation)
