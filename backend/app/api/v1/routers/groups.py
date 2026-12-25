"""Security groups: members + rights on document types; usable as audience of views, workflow assignees, notifications."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import Conflict, ValidationFailed
from app.database.session import get_db
from app.models import DocumentType, Group, GroupMember, User, UserTenant
from app.repositories.base import get_owned
from app.schemas.common import Message
from app.security.context import Principal, require
from app.security.doc_access import UNCLASSIFIED

router = APIRouter(prefix="/groups", tags=["Security groups"])


class GroupIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    member_ids: list[uuid.UUID] = Field(default_factory=list, max_length=2000)
    document_type_scope: list[str] | None = None


def _out(db: Session, g: Group) -> dict[str, Any]:
    members = db.execute(select(User.id, User.full_name, User.email).join(GroupMember, GroupMember.user_id == User.id)
                         .where(GroupMember.group_id == g.id).order_by(User.full_name)).all()
    return {"id": str(g.id), "name": g.name, "description": g.description, "document_type_scope": g.document_type_scope,
            "members": [{"id": str(i), "full_name": n, "email": e} for i, n, e in members]}


def _apply(db: Session, p: Principal, g: Group, body: GroupIn) -> None:
    g.name, g.description = body.name.strip(), body.description
    if body.document_type_scope is None:
        g.document_type_scope = None
    else:
        ids = {uuid.UUID(i) for i in body.document_type_scope if i != UNCLASSIFIED}
        known = set(db.scalars(select(DocumentType.id).where(DocumentType.tenant_id == p.tenant_id, DocumentType.id.in_(ids))))
        if known != ids:
            raise ValidationFailed("Unknown document type", code="invalid_scope")
        g.document_type_scope = sorted(str(i) for i in ids) + ([UNCLASSIFIED] if UNCLASSIFIED in body.document_type_scope else [])
    members = set(db.scalars(select(UserTenant.user_id).where(UserTenant.tenant_id == p.tenant_id,
                                                              UserTenant.user_id.in_(body.member_ids))))
    if members != set(body.member_ids):
        raise ValidationFailed("Every member must belong to the organisation", code="invalid_member")
    current = {m.user_id: m for m in db.scalars(select(GroupMember).where(GroupMember.group_id == g.id))}
    for uid, m in current.items():
        if uid not in members:
            db.delete(m)
    for uid in members - set(current):
        db.add(GroupMember(tenant_id=p.tenant_id, group_id=g.id, user_id=uid))
    db.flush()


@router.get("")
def list_groups(p: Principal = Depends(require("group:read")), db: Session = Depends(get_db, scope="function")) -> list[dict[str, Any]]:
    return [_out(db, g) for g in db.scalars(select(Group).where(Group.tenant_id == p.tenant_id).order_by(Group.name))]


@router.post("", status_code=201)
def create_group(body: GroupIn, p: Principal = Depends(require("group:create")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    if db.scalar(select(Group.id).where(Group.tenant_id == p.tenant_id, Group.name == body.name.strip())):
        raise Conflict("A group with this name already exists", code="group_exists")
    g = Group(tenant_id=p.tenant_id, name=body.name.strip())
    db.add(g)
    db.flush()
    _apply(db, p, g, body)
    p.audit(db, "group.created", resource_type="group", resource_id=g.id, details={"name": g.name})
    db.commit()
    return _out(db, g)


@router.put("/{group_id}")
def update_group(group_id: uuid.UUID, body: GroupIn, p: Principal = Depends(require("group:update")),
                 db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    g = get_owned(db, Group, p.tenant_id, group_id, label="Group")
    _apply(db, p, g, body)
    p.audit(db, "group.updated", resource_type="group", resource_id=g.id,
            details={"members": len(body.member_ids), "scope": g.document_type_scope})
    db.commit()
    return _out(db, g)


@router.delete("/{group_id}", response_model=Message)
def delete_group(group_id: uuid.UUID, p: Principal = Depends(require("group:delete")), db: Session = Depends(get_db, scope="function")) -> Message:
    db.delete(get_owned(db, Group, p.tenant_id, group_id, label="Group"))
    p.audit(db, "group.deleted", resource_type="group", resource_id=group_id)
    db.commit()
    return Message(message="Group deleted")
