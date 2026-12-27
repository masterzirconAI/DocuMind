"""Discussions started on a document, several documents or a binder.

The author picks the target and tags the participants (who must be able to open the documents). Participants post
messages and may mention one another; only the author adds people or closes the discussion, with an optional
conclusion. Everything — messages, people added, closure — is kept in the database and stays readable after closing."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.errors import Forbidden, NotFound, ValidationFailed
from app.models import Discussion, DiscussionMessage, Document, User, UserTenant
from app.security import doc_access

MAX_PARTICIPANTS = 30


def _names(db: Session, ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    return dict(db.execute(select(User.id, User.full_name).where(User.id.in_(ids))).all()) if ids else {}


def _check_people(db: Session, principal: Any, user_ids: list[uuid.UUID], docs: list[Document]) -> list[uuid.UUID]:
    members = set(db.scalars(select(UserTenant.user_id).where(UserTenant.tenant_id == principal.tenant_id, UserTenant.user_id.in_(user_ids))))
    out = []
    names = _names(db, set(user_ids))
    for uid in dict.fromkeys(user_ids):
        if uid not in members:
            raise ValidationFailed("Une des personnes n'appartient pas à l'organisation")
        scope = doc_access.compute(db, principal.tenant_id, uid)
        visible = set(db.scalars(select(Document.id).where(Document.id.in_([d.id for d in docs]), doc_access.condition(db, scope))))
        if len(visible) < len(docs):
            raise ValidationFailed(f"{names.get(uid, 'Une personne')} n'a pas accès à tous les documents de la discussion")
        out.append(uid)
    return out


def _notify(db: Session, d: Discussion, users: list[uuid.UUID], title: str, body: str) -> None:
    from app.services.notification_service import notify

    if users:
        try:
            notify(db, d.tenant_id, users, kind="discussion", title=title, body=body[:300], link=f"/discussions?id={d.id}")
        except Exception:  # noqa: BLE001, S110 — a notification failure must not lose the message
            pass


def _event(db: Session, d: Discussion, author: uuid.UUID, text: str) -> None:
    db.add(DiscussionMessage(tenant_id=d.tenant_id, discussion_id=d.id, author_id=author, body=text, mentions=[], kind="event"))


def start(db: Session, principal: Any, *, target_type: str, target_ref: str, title: str, participants: list[uuid.UUID],
          message: str | None) -> Discussion:
    from app.services.assignment_service import _docs_for

    docs = _docs_for(db, principal, target_type, target_ref)
    people = [u for u in participants if u != principal.user.id][:MAX_PARTICIPANTS]
    if not people:
        raise ValidationFailed("Taguez au moins une personne pour discuter")
    _check_people(db, principal, people, docs)
    label = docs[0].title if target_type == "document" and len(docs) == 1 else (
        f"Classeur {target_ref}" if target_type == "binder" else f"{len(docs)} documents")
    now = datetime.now(UTC)
    d = Discussion(tenant_id=principal.tenant_id, target_type=target_type, target_ref=target_ref[:300], target_label=label[:300],
                   document_ids=[str(x.id) for x in docs], title=title.strip()[:200], created_by=principal.user.id,
                   participants=[str(principal.user.id)] + [str(u) for u in people], status="open", last_message_at=now)
    db.add(d)
    db.flush()
    names = _names(db, set(people))
    _event(db, d, principal.user.id, f"{principal.user.full_name} a lancé la discussion avec " + ", ".join(names.get(u, "?") for u in people))
    if message and message.strip():
        db.add(DiscussionMessage(tenant_id=d.tenant_id, discussion_id=d.id, author_id=principal.user.id, body=message.strip()[:10_000], mentions=[]))
    db.flush()
    _notify(db, d, people, f"{principal.user.full_name} vous invite à la discussion « {d.title} »", message or label)
    return d


def get(db: Session, principal: Any, discussion_id: uuid.UUID) -> Discussion:
    d = db.get(Discussion, discussion_id)
    if d is None or d.tenant_id != principal.tenant_id:
        raise NotFound("Discussion introuvable")
    if str(principal.user.id) not in d.participants and "tenant_settings:administer" not in principal.permissions:
        raise Forbidden("Vous ne participez pas à cette discussion")
    return d


def post(db: Session, principal: Any, d: Discussion, body: str, mentions: list[uuid.UUID]) -> DiscussionMessage:
    if d.status != "open":
        raise ValidationFailed("Cette discussion est clôturée", code="discussion_closed")
    if str(principal.user.id) not in d.participants:
        raise Forbidden("Seuls les participants écrivent dans la discussion")
    valid = [m for m in mentions if str(m) in d.participants]
    m = DiscussionMessage(tenant_id=d.tenant_id, discussion_id=d.id, author_id=principal.user.id, body=body.strip()[:10_000],
                          mentions=[str(x) for x in valid])
    db.add(m)
    d.last_message_at = datetime.now(UTC)
    db.flush()
    others = [uuid.UUID(u) for u in d.participants if u != str(principal.user.id)]
    _notify(db, d, others, f"{principal.user.full_name} dans « {d.title} »", body)
    return m


def add_people(db: Session, principal: Any, d: Discussion, user_ids: list[uuid.UUID]) -> Discussion:
    if d.created_by != principal.user.id:
        raise Forbidden("Seule la personne qui a lancé la discussion peut ajouter des participants")
    if d.status != "open":
        raise ValidationFailed("Cette discussion est clôturée", code="discussion_closed")
    new = [u for u in user_ids if str(u) not in d.participants]
    if not new:
        return d
    if len(d.participants) + len(new) > MAX_PARTICIPANTS + 1:
        raise ValidationFailed("Trop de participants")
    docs = db.scalars(select(Document).where(Document.id.in_([uuid.UUID(x) for x in d.document_ids]), Document.deleted_at.is_(None))).all()
    _check_people(db, principal, new, list(docs))
    d.participants = d.participants + [str(u) for u in new]
    names = _names(db, set(new))
    _event(db, d, principal.user.id, f"{principal.user.full_name} a ajouté " + ", ".join(names.get(u, "?") for u in new))
    db.flush()
    _notify(db, d, new, f"{principal.user.full_name} vous ajoute à la discussion « {d.title} »", d.target_label)
    return d


def close(db: Session, principal: Any, d: Discussion, conclusion: str | None) -> Discussion:
    if d.created_by != principal.user.id:
        raise Forbidden("Seule la personne qui a lancé la discussion peut la clôturer")
    if d.status == "closed":
        raise ValidationFailed("Discussion déjà clôturée", code="discussion_closed")
    d.status, d.closed_at, d.closed_by = "closed", datetime.now(UTC), principal.user.id
    d.conclusion = (conclusion or "").strip()[:4000] or None
    _event(db, d, principal.user.id, f"{principal.user.full_name} a clôturé la discussion" + (f" : {d.conclusion}" if d.conclusion else ""))
    db.flush()
    others = [uuid.UUID(u) for u in d.participants if u != str(principal.user.id)]
    _notify(db, d, others, f"Discussion « {d.title} » clôturée", d.conclusion or "")
    return d


def listing(db: Session, principal: Any, *, status: str | None, document_id: uuid.UUID | None, binder: str | None) -> list[Discussion]:
    me = str(principal.user.id)
    q = select(Discussion).where(Discussion.tenant_id == principal.tenant_id, Discussion.participants.contains([me]))
    if status in ("open", "closed"):
        q = q.where(Discussion.status == status)
    if document_id:
        q = q.where(or_(Discussion.document_ids.contains([str(document_id)]),
                        (Discussion.target_type == "document") & (Discussion.target_ref == str(document_id))))
    if binder:
        q = q.where(Discussion.target_type == "binder", Discussion.target_ref == binder)
    return list(db.scalars(q.order_by(Discussion.status, Discussion.last_message_at.desc().nullslast()).limit(200)))


def out(db: Session, principal: Any, d: Discussion, *, messages: bool = False) -> dict[str, Any]:
    ids = {uuid.UUID(u) for u in d.participants} | ({d.created_by} if d.created_by else set())
    msgs = db.scalars(select(DiscussionMessage).where(DiscussionMessage.discussion_id == d.id).order_by(DiscussionMessage.created_at)).all() if messages else []
    ids |= {m.author_id for m in msgs if m.author_id}
    names = _names(db, ids)
    count = db.scalar(select(func.count(DiscussionMessage.id)).where(DiscussionMessage.discussion_id == d.id, DiscussionMessage.kind == "message"))
    res = {"id": str(d.id), "title": d.title, "target_type": d.target_type, "target_ref": d.target_ref, "target_label": d.target_label,
           "document_ids": d.document_ids, "status": d.status, "created_by": names.get(d.created_by), "created_by_id": str(d.created_by) if d.created_by else None,
           "mine": d.created_by == principal.user.id, "participants": [{"id": u, "name": names.get(uuid.UUID(u))} for u in d.participants],
           "created_at": d.created_at, "last_message_at": d.last_message_at, "closed_at": d.closed_at, "closed_by": names.get(d.closed_by),
           "conclusion": d.conclusion, "messages_count": count or 0}
    if messages:
        res["messages"] = [{"id": str(m.id), "kind": m.kind, "author": names.get(m.author_id), "author_id": str(m.author_id) if m.author_id else None,
                            "mine": m.author_id == principal.user.id, "body": m.body,
                            "mentions": [names.get(uuid.UUID(x)) for x in m.mentions], "created_at": m.created_at} for m in msgs]
    return res
