"""AI workforce API: catalogue, configuration (AI administrators), conversations and confirmations."""

from __future__ import annotations

import uuid
from typing import Any, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.providers import AIProviderError
from app.core.errors import Conflict, Forbidden, NotFound, ValidationFailed
from app.database.session import get_db
from app.models import AIAgent, AIProvider, LinaConversation, LinaMessage
from app.security.context import Principal, require
from app.security.permissions import ALL_PERMISSIONS
from app.services import agent_service, ai_service, lina_service
from app.services.license_service import require_module

router = APIRouter(prefix="/agents", tags=["AI agents"], dependencies=[Depends(require_module("agents"))])
ADMIN = "prompt:administer"


class Sources(BaseModel):
    folder_ids: list[uuid.UUID] = Field(default_factory=list, max_length=50)
    document_type_ids: list[uuid.UUID] = Field(default_factory=list, max_length=100)
    tags: list[str] = Field(default_factory=list, max_length=50)


class AgentIn(BaseModel):
    code: str | None = Field(default=None, min_length=2, max_length=60, pattern=r"^[a-z][a-z0-9_]*$")
    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    role: str = Field(min_length=1, max_length=200)
    system_prompt: str = Field(min_length=10, max_length=20_000)
    context: str | None = Field(default=None, max_length=20_000)
    provider_id: uuid.UUID | None = None
    model: str | None = Field(default=None, max_length=120)
    tools: list[str] = Field(default_factory=list, max_length=30)
    required_permissions: list[str] = Field(default_factory=list, max_length=30)
    allowed_roles: list[str] = Field(default_factory=list, max_length=30)
    sources: Sources = Field(default_factory=Sources)
    monthly_credit_quota: int | None = Field(default=None, ge=0)
    user_daily_message_quota: int | None = Field(default=None, ge=0)
    status: Literal["active", "disabled"] = "active"
    icon: str | None = Field(default=None, max_length=40)


class AskIn(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    conversation_id: uuid.UUID | None = None


class ActionIn(BaseModel):
    approve: bool


def _agent(db: Session, p: Principal, agent_id: uuid.UUID) -> AIAgent:
    agent = db.scalar(select(AIAgent).where(AIAgent.id == agent_id, AIAgent.tenant_id == p.tenant_id))
    if agent is None:
        raise NotFound("Agent not found")
    return agent


def _validate(db: Session, p: Principal, body: AgentIn) -> dict[str, Any]:
    data = body.model_dump()
    data["tools"] = agent_service.validate_tools(body.tools)
    bad = [x for x in body.required_permissions if x not in ALL_PERMISSIONS]
    if bad:
        raise ValidationFailed(f"Unknown permissions: {', '.join(bad)}", code="unknown_permission")
    if body.provider_id and not db.scalar(select(AIProvider.id).where(AIProvider.id == body.provider_id,
                                                                     AIProvider.tenant_id == p.tenant_id)):
        raise ValidationFailed("Unknown AI provider", code="unknown_provider")
    data["sources"] = body.sources.model_dump(mode="json")
    return data


@router.get("")
def list_agents(p: Principal = Depends(require("ai_assistant:read")), db: Session = Depends(get_db, scope="function")) -> list[dict[str, Any]]:
    agent_service.ensure_agents(db, p.tenant_id)
    db.commit()
    admin = ADMIN in p.permissions
    rows = db.scalars(select(AIAgent).where(AIAgent.tenant_id == p.tenant_id).order_by(AIAgent.is_system.desc(), AIAgent.name))
    return [agent_service.agent_out(db, a, p, admin=admin) for a in rows if admin or a.status == "active"]


@router.get("/tools")
def list_tools(p: Principal = Depends(require("ai_assistant:read"))) -> list[dict[str, Any]]:
    return [{"name": t.name, "label": t.label, "description": t.doc, "mutating": t.mutating, "permission": t.permission,
             "module": t.module} for t in agent_service.TOOLS.values()]


@router.post("", status_code=201)
def create_agent(body: AgentIn, p: Principal = Depends(require(ADMIN)), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    data = _validate(db, p, body)
    if not data.get("code"):
        raise ValidationFailed("code is required", code="code_required")
    if db.scalar(select(AIAgent.id).where(AIAgent.tenant_id == p.tenant_id, AIAgent.code == data["code"])):
        raise Conflict("An agent with this code already exists", code="agent_code_taken")
    agent = AIAgent(tenant_id=p.tenant_id, created_by=p.user.id, is_system=False, **data)
    db.add(agent)
    db.flush()
    p.audit(db, "agent.created", resource_type="ai_agent", resource_id=agent.id, details={"code": agent.code})
    db.commit()
    return agent_service.agent_out(db, agent, p, admin=True)


@router.put("/{agent_id}")
def update_agent(agent_id: uuid.UUID, body: AgentIn, p: Principal = Depends(require(ADMIN)), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    agent = _agent(db, p, agent_id)
    data = _validate(db, p, body)
    data.pop("code", None)  # the Agent ID is stable
    for k, v in data.items():
        setattr(agent, k, v)
    p.audit(db, "agent.updated", resource_type="ai_agent", resource_id=agent.id,
            details={"code": agent.code, "tools": agent.tools, "status": agent.status})
    db.commit()
    return agent_service.agent_out(db, agent, p, admin=True)


@router.delete("/{agent_id}")
def delete_agent(agent_id: uuid.UUID, p: Principal = Depends(require(ADMIN)), db: Session = Depends(get_db, scope="function")) -> dict[str, str]:
    agent = _agent(db, p, agent_id)
    if agent.is_system:
        raise Conflict("System agents can be disabled, not deleted", code="system_agent")
    db.delete(agent)
    p.audit(db, "agent.deleted", resource_type="ai_agent", resource_id=agent_id, details={"code": agent.code})
    db.commit()
    return {"status": "deleted"}


@router.get("/{agent_id}/conversations")
def conversations(agent_id: uuid.UUID, p: Principal = Depends(require("ai_assistant:read")),
                  db: Session = Depends(get_db, scope="function")) -> list[dict[str, Any]]:
    agent = _agent(db, p, agent_id)
    rows = db.scalars(select(LinaConversation).where(LinaConversation.tenant_id == p.tenant_id, LinaConversation.user_id == p.user.id,
                                                     LinaConversation.agent_id == agent.id)
                      .order_by(LinaConversation.updated_at.desc()).limit(100))
    return [lina_service.conversation_out(c) for c in rows]


@router.get("/{agent_id}/conversations/{conversation_id}")
def conversation(agent_id: uuid.UUID, conversation_id: uuid.UUID, p: Principal = Depends(require("ai_assistant:read")),
                 db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    conv = lina_service.get_conversation(db, p.tenant_id, p.user.id, conversation_id)
    if conv.agent_id != agent_id:
        raise NotFound("Conversation not found")
    return lina_service.conversation_out(conv, with_messages=True)


@router.post("/{agent_id}/ask")
def ask(agent_id: uuid.UUID, body: AskIn, p: Principal = Depends(require("ai_assistant:read")),
        db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    agent = _agent(db, p, agent_id)
    ok, why = agent_service.usable(db, p, agent)
    if not ok:
        raise Forbidden(why or "Agent unavailable", code="agent_unavailable")
    if ai_service.active_provider(db, p.tenant_id, agent.provider_id) is None:
        raise Conflict("This agent needs an AI provider: configure one in Administration → Intelligence IA",
                       code="ai_not_configured")
    if body.conversation_id:
        conv = lina_service.get_conversation(db, p.tenant_id, p.user.id, body.conversation_id)
        if conv.agent_id != agent.id:
            raise NotFound("Conversation not found")
    else:
        conv = LinaConversation(tenant_id=p.tenant_id, user_id=p.user.id, title="Nouvelle conversation",
                                scope={"assistant": agent.code}, agent_id=agent.id)
        db.add(conv)
        db.flush()
    try:
        reply = agent_service.ask(db, p, agent, conv, body.message)
    except AIProviderError as exc:
        db.commit()
        raise ValidationFailed(f"The AI provider did not answer: {exc}", code="ai_provider_error") from exc
    p.audit(db, "agent.asked", resource_type="ai_agent", resource_id=agent.id,
            details={"conversation_id": str(conv.id), "tools": [a["tool"] for a in reply.meta.get("actions", [])],
                     "proposed": [a["tool"] for a in reply.meta.get("pending_actions", [])]})
    db.commit()
    db.refresh(conv)
    return {"conversation": lina_service.conversation_out(conv), "message": lina_service.message_out(reply)}


@router.post("/{agent_id}/messages/{message_id}/actions/{action_id}")
def resolve_action(agent_id: uuid.UUID, message_id: uuid.UUID, action_id: str, body: ActionIn,
                   p: Principal = Depends(require("ai_assistant:read")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    agent = _agent(db, p, agent_id)
    msg = db.scalar(select(LinaMessage).join(LinaConversation, LinaConversation.id == LinaMessage.conversation_id).where(
        LinaMessage.id == message_id, LinaConversation.user_id == p.user.id, LinaConversation.agent_id == agent.id,
        LinaConversation.tenant_id == p.tenant_id))
    if msg is None:
        raise NotFound("Message not found")
    action = agent_service.resolve_action(db, p, agent, msg, action_id, body.approve)
    p.audit(db, "agent.action_confirmed" if body.approve else "agent.action_rejected", resource_type="ai_agent",
            resource_id=agent.id, details={"tool": action["tool"], "status": action["status"], "args": action["args"]})
    db.commit()
    return action
