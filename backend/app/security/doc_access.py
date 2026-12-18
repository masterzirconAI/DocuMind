"""Access matrix by document type.

Each role may restrict the document types its members can see (``roles.document_type_scope``):
``null`` = every type; a list = only those types (``"unclassified"`` in the list also allows documents
without a type). A user's effective scope is the union of their roles; one unrestricted role = no restriction.

The scope is computed once per request (``get_principal``) and stored on the request's DB session
(``session.info``), so every document read path — lists, detail, download, search, Lina, Victor, sharing —
applies the same rule. Background jobs (pipeline, connectors) use their own sessions: no scope.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import false, or_, select, true
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement

UNCLASSIFIED = "unclassified"


@dataclass(frozen=True)
class DocScope:
    type_ids: frozenset[uuid.UUID]
    unclassified: bool


KEY = "doc_scope"


def compute(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID) -> DocScope | None:
    """Roles define the base matrix; security groups the user belongs to add document types on top."""
    from app.models import Group, GroupMember, Role, UserRole

    scopes = list(db.scalars(select(Role.document_type_scope).join(UserRole, UserRole.role_id == Role.id)
                             .where(UserRole.user_id == user_id, UserRole.tenant_id == tenant_id)))
    if not scopes or any(s is None for s in scopes):
        return None
    scopes += [s for s in db.scalars(select(Group.document_type_scope).join(GroupMember, GroupMember.group_id == Group.id)
                                     .where(GroupMember.user_id == user_id, GroupMember.tenant_id == tenant_id)) if s]
    ids: set[uuid.UUID] = set()
    unclassified = False
    for s in scopes:
        for item in s:
            if item == UNCLASSIFIED:
                unclassified = True
            else:
                ids.add(uuid.UUID(str(item)))
    return DocScope(frozenset(ids), unclassified)


def set_scope(db: Session, scope: DocScope | None) -> None:
    db.info[KEY] = scope


def current(db: Session) -> DocScope | None:
    return db.info.get(KEY)


def condition(db: Session, scope: DocScope | None | str = "session") -> ColumnElement[bool]:
    """SQL condition on ``Document`` (always true when unrestricted)."""
    from app.models import Document

    sc = current(db) if scope == "session" else scope
    if sc is None:
        return true()
    assert isinstance(sc, DocScope)
    parts = []
    if sc.type_ids:
        parts.append(Document.document_type_id.in_(sc.type_ids))
    if sc.unclassified:
        parts.append(Document.document_type_id.is_(None))
    return or_(*parts) if parts else false()


def allows(db: Session, document_type_id: uuid.UUID | None) -> bool:
    sc = current(db)
    if sc is None:
        return True
    return sc.unclassified if document_type_id is None else document_type_id in sc.type_ids
