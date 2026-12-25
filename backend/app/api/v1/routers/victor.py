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


class AskIn(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    conversation_id: uuid.UUID | None = None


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
        reply = victor_service.ask(db, p, conv, body.message)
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
                for kind, payload in victor_service.ask_iter(s, principal, conversation, body.message):
                    if kind == "thinking":
                        yield sse("thinking", {"step": payload})
                    elif kind == "step":
                        yield sse("step", payload)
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
