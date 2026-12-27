"""Discussions on a document or a binder (forum threads, closed by their author, history kept)."""
from __future__ import annotations

import uuid
from typing import Any, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.security.context import Principal, require
from app.services import discussion_service as svc

router = APIRouter(prefix="/discussions", tags=["Discussions"])


class StartIn(BaseModel):
    target_type: Literal["document", "binder"] = "document"
    target_ref: str = Field(min_length=1, max_length=4000)
    title: str = Field(min_length=1, max_length=200)
    participants: list[uuid.UUID] = Field(min_length=1, max_length=svc.MAX_PARTICIPANTS)
    message: str | None = Field(default=None, max_length=10_000)


class MessageIn(BaseModel):
    body: str = Field(min_length=1, max_length=10_000)
    mentions: list[uuid.UUID] = Field(default_factory=list, max_length=20)


class PeopleIn(BaseModel):
    participants: list[uuid.UUID] = Field(min_length=1, max_length=svc.MAX_PARTICIPANTS)


class CloseIn(BaseModel):
    conclusion: str | None = Field(default=None, max_length=4000)


@router.post("", status_code=201)
def start(body: StartIn, p: Principal = Depends(require("document:read")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    d = svc.start(db, p, target_type=body.target_type, target_ref=body.target_ref, title=body.title, participants=body.participants, message=body.message)
    p.audit(db, "discussion.started", resource_type="discussion", resource_id=d.id,
            details={"target": f"{d.target_type}:{d.target_ref}"[:300], "participants": len(d.participants)})
    return svc.out(db, p, d, messages=True)


@router.get("")
def listing(status: str | None = None, document_id: uuid.UUID | None = None, binder: str | None = None,
            p: Principal = Depends(require("document:read")), db: Session = Depends(get_db, scope="function")) -> list[dict[str, Any]]:
    return [svc.out(db, p, d) for d in svc.listing(db, p, status=status, document_id=document_id, binder=binder)]


@router.get("/{discussion_id}")
def detail(discussion_id: uuid.UUID, p: Principal = Depends(require("document:read")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    return svc.out(db, p, svc.get(db, p, discussion_id), messages=True)


@router.post("/{discussion_id}/messages", status_code=201)
def post(discussion_id: uuid.UUID, body: MessageIn, p: Principal = Depends(require("document:read")),
         db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    d = svc.get(db, p, discussion_id)
    svc.post(db, p, d, body.body, body.mentions)
    return svc.out(db, p, d, messages=True)


@router.post("/{discussion_id}/participants")
def add_people(discussion_id: uuid.UUID, body: PeopleIn, p: Principal = Depends(require("document:read")),
               db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    d = svc.add_people(db, p, svc.get(db, p, discussion_id), body.participants)
    p.audit(db, "discussion.participants_added", resource_type="discussion", resource_id=d.id, details={"count": len(body.participants)})
    return svc.out(db, p, d, messages=True)


@router.post("/{discussion_id}/close")
def close(discussion_id: uuid.UUID, body: CloseIn, p: Principal = Depends(require("document:read")),
          db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    d = svc.close(db, p, svc.get(db, p, discussion_id), body.conclusion)
    p.audit(db, "discussion.closed", resource_type="discussion", resource_id=d.id, details={"conclusion": (d.conclusion or "")[:300]})
    return svc.out(db, p, d, messages=True)
