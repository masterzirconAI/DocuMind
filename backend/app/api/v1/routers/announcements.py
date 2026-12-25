"""Announcements.

Any member can send an announcement to people, security groups or services of the organisation: an incident notice
or a request for information on a given subject. Recipients see it as a pop-up until they acknowledge it (or answer
it, when an answer is required). The author follows who has read and who has answered. ``announcement:administer``
is needed to address the whole organisation and to see or close everybody's announcements.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.errors import Forbidden, NotFound, ValidationFailed
from app.database.session import get_db
from app.models import Announcement, AnnouncementRecipient, Group, GroupMember, User, UserTenant
from app.models.identity import MembershipStatus
from app.models.organization import TenantService, TenantServiceMember
from app.security.context import Principal, require
from app.services.notification_service import notify

router = APIRouter(tags=["Announcements"])
MAX_PER_HOUR = 20
ADMIN = "announcement:administer"
SEVERITY_ORDER = {"critical": 0, "warning": 1, "info": 2}


class Audience(BaseModel):
    all: bool = False
    users: list[uuid.UUID] = Field(default_factory=list, max_length=2000)
    groups: list[uuid.UUID] = Field(default_factory=list, max_length=200)
    services: list[uuid.UUID] = Field(default_factory=list, max_length=200)


class AnnouncementIn(BaseModel):
    kind: Literal["info", "incident", "question"] = "info"
    severity: Literal["info", "warning", "critical"] = "info"
    title: str = Field(min_length=3, max_length=200)
    subject: str | None = Field(default=None, max_length=200)
    body: str = Field(min_length=3, max_length=10_000)
    response_required: bool = False
    audience: Audience
    expires_at: datetime | None = None

    @model_validator(mode="after")
    def _coherent(self) -> AnnouncementIn:
        if self.kind == "question":
            self.response_required = True
        if self.expires_at and self.expires_at.tzinfo is None:
            self.expires_at = self.expires_at.replace(tzinfo=UTC)
        return self


class AckIn(BaseModel):
    response: str | None = Field(default=None, max_length=5000)


def _active_members(db: Session, tenant_id: uuid.UUID) -> select:  # type: ignore[valid-type]
    return (select(UserTenant.user_id).join(User, User.id == UserTenant.user_id)
            .where(UserTenant.tenant_id == tenant_id, UserTenant.status == MembershipStatus.active, User.is_active.is_(True)))


def _resolve(db: Session, tenant_id: uuid.UUID, a: Audience) -> set[uuid.UUID]:
    members: set[uuid.UUID] = set(db.scalars(_active_members(db, tenant_id)))
    if a.all:
        return members
    ids: set[uuid.UUID] = set(a.users)
    if a.groups:
        ids |= set(db.scalars(select(GroupMember.user_id).where(GroupMember.tenant_id == tenant_id, GroupMember.group_id.in_(a.groups))))
    if a.services:
        ids |= set(db.scalars(select(TenantServiceMember.user_id).where(TenantServiceMember.tenant_id == tenant_id,
                                                                        TenantServiceMember.service_id.in_(a.services))))
    return ids & members  # never reach someone outside the organisation or deactivated


def _names(db: Session, ids: set[uuid.UUID]) -> dict[uuid.UUID, tuple[str, str]]:
    if not ids:
        return {}
    return {i: (n, e) for i, n, e in db.execute(select(User.id, User.full_name, User.email).where(User.id.in_(ids)))}


def _expired(a: Announcement) -> bool:
    return bool(a.expires_at and a.expires_at <= datetime.now(UTC))


def _summary(a: Announcement, author: str | None, stats: tuple[int, int, int] | None = None) -> dict[str, Any]:
    seen, acked, answered = stats or (0, 0, 0)
    return {"id": str(a.id), "kind": a.kind, "severity": a.severity, "title": a.title, "subject": a.subject, "body": a.body,
            "response_required": a.response_required, "audience": a.audience,
            "status": "expired" if a.status == "active" and _expired(a) else a.status,
            "expires_at": a.expires_at, "closed_at": a.closed_at, "created_at": a.created_at, "author_name": author,
            "author_id": str(a.author_id) if a.author_id else None,
            "recipient_count": a.recipient_count, "seen_count": seen, "acknowledged_count": acked, "answered_count": answered}


def _stats(db: Session, ids: list[uuid.UUID]) -> dict[uuid.UUID, tuple[int, int, int]]:
    if not ids:
        return {}
    rows = db.execute(select(AnnouncementRecipient.announcement_id,
                             func.count(AnnouncementRecipient.seen_at), func.count(AnnouncementRecipient.acknowledged_at),
                             func.count(AnnouncementRecipient.responded_at))
                      .where(AnnouncementRecipient.announcement_id.in_(ids)).group_by(AnnouncementRecipient.announcement_id))
    return {r[0]: (r[1], r[2], r[3]) for r in rows}


def _get(db: Session, p: Principal, announcement_id: uuid.UUID) -> Announcement:
    a = db.get(Announcement, announcement_id)
    if a is None or a.tenant_id != p.tenant_id:
        raise NotFound("Annonce introuvable", code="announcement_not_found")
    return a


def _manage(p: Principal, a: Announcement) -> None:
    if a.author_id != p.user.id and not p.can(ADMIN):
        raise Forbidden("Seul l'auteur ou un administrateur peut gérer cette annonce", code="announcement_forbidden")


@router.get("/announcements/audience")
def audience_directory(p: Principal = Depends(require()), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    """People, groups and services one can address (names only: a directory, not the administration data)."""
    tid = p.tenant_id
    people = db.execute(select(User.id, User.full_name, User.email, UserTenant.department, UserTenant.job_title)
                        .join(UserTenant, UserTenant.user_id == User.id)
                        .where(UserTenant.tenant_id == tid, UserTenant.status == MembershipStatus.active, User.is_active.is_(True))
                        .order_by(User.full_name)).all()
    groups = db.execute(select(Group.id, Group.name, func.count(GroupMember.id)).outerjoin(GroupMember, GroupMember.group_id == Group.id)
                        .where(Group.tenant_id == tid).group_by(Group.id).order_by(Group.name)).all()
    services = db.execute(select(TenantService.id, TenantService.name, func.count(TenantServiceMember.id))
                          .outerjoin(TenantServiceMember, TenantServiceMember.service_id == TenantService.id)
                          .where(TenantService.tenant_id == tid, TenantService.is_active.is_(True))
                          .group_by(TenantService.id).order_by(TenantService.name)).all()
    return {"can_address_all": p.can(ADMIN), "member_count": len(people),
            "users": [{"id": str(i), "full_name": n, "email": e, "department": d, "job_title": j}
                      for i, n, e, d, j in people if i != p.user.id],
            "groups": [{"id": str(i), "name": n, "member_count": c} for i, n, c in groups],
            "services": [{"id": str(i), "name": n, "member_count": c} for i, n, c in services]}


@router.post("/announcements/preview")
def preview(body: Audience, p: Principal = Depends(require()), db: Session = Depends(get_db, scope="function")) -> dict[str, int]:
    if body.all and not p.can(ADMIN):
        raise Forbidden("Seul un administrateur peut écrire à toute l'organisation", code="announcement_all_forbidden")
    return {"recipients": len(_resolve(db, p.tenant_id, body) - {p.user.id})}


@router.post("/announcements", status_code=201)
def create(body: AnnouncementIn, p: Principal = Depends(require()), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    if body.audience.all and not p.can(ADMIN):
        raise Forbidden("Seul un administrateur peut écrire à toute l'organisation", code="announcement_all_forbidden")
    if body.expires_at and body.expires_at <= datetime.now(UTC):
        raise ValidationFailed("La date d'expiration doit être dans le futur", code="announcement_expiry_past")
    recent = db.scalar(select(func.count(Announcement.id)).where(
        Announcement.tenant_id == p.tenant_id, Announcement.author_id == p.user.id,
        Announcement.created_at >= datetime.now(UTC) - timedelta(hours=1))) or 0
    if recent >= MAX_PER_HOUR:
        raise ValidationFailed("Trop d'annonces envoyées en une heure, réessayez plus tard", code="announcement_rate_limited")
    recipients = _resolve(db, p.tenant_id, body.audience) - {p.user.id}
    if not recipients:
        raise ValidationFailed("Aucun destinataire actif dans la sélection", code="announcement_no_recipient")
    a = Announcement(tenant_id=p.tenant_id, author_id=p.user.id, kind=body.kind,
                     severity=body.severity if body.kind == "incident" else "info",
                     title=body.title.strip(), subject=(body.subject or "").strip() or None, body=body.body.strip(),
                     response_required=body.response_required, audience=body.audience.model_dump(mode="json"),
                     expires_at=body.expires_at, recipient_count=len(recipients))
    db.add(a)
    db.flush()
    for uid in recipients:
        db.add(AnnouncementRecipient(tenant_id=p.tenant_id, announcement_id=a.id, user_id=uid))
    notify(db, p.tenant_id, list(recipients), kind="announcement", title=f"Annonce : {a.title}", body=a.body[:500],
           link="/announcements", data={"announcement_id": str(a.id)}, email=a.severity == "critical")
    p.audit(db, "announcement.create", resource_type="announcement", resource_id=a.id,
            details={"kind": a.kind, "recipients": len(recipients), "all": body.audience.all})
    db.commit()
    return _summary(a, p.user.full_name)


@router.get("/announcements/inbox")
def inbox(p: Principal = Depends(require()), db: Session = Depends(get_db, scope="function")) -> list[dict[str, Any]]:
    """Announcements still waiting for the current user: what the pop-up shows."""
    now = datetime.now(UTC)
    rows = db.execute(select(Announcement, AnnouncementRecipient).join(AnnouncementRecipient)
                      .where(AnnouncementRecipient.tenant_id == p.tenant_id, AnnouncementRecipient.user_id == p.user.id,
                             AnnouncementRecipient.acknowledged_at.is_(None), Announcement.status == "active",
                             or_(Announcement.expires_at.is_(None), Announcement.expires_at > now))).tuples().all()
    rows = list(rows)
    names = _names(db, {a.author_id for a, _ in rows if a.author_id})
    rows.sort(key=lambda r: (SEVERITY_ORDER.get(r[0].severity, 9), r[0].created_at))
    changed = False
    out = []
    for a, r in rows[:20]:
        if r.seen_at is None:
            r.seen_at, changed = now, True
        out.append(_summary(a, names.get(a.author_id, (None,))[0]))  # type: ignore[arg-type]
    if changed:
        db.commit()
    return out


@router.post("/announcements/{announcement_id}/ack")
def acknowledge(announcement_id: uuid.UUID, body: AckIn, p: Principal = Depends(require()), db: Session = Depends(get_db, scope="function")) -> dict[str, bool]:
    a = _get(db, p, announcement_id)
    r = db.scalar(select(AnnouncementRecipient).where(AnnouncementRecipient.announcement_id == a.id,
                                                      AnnouncementRecipient.user_id == p.user.id))
    if r is None:
        raise NotFound("Annonce introuvable", code="announcement_not_found")
    answer = (body.response or "").strip()
    if a.response_required and not answer and r.responded_at is None:
        raise ValidationFailed("Une réponse est attendue pour cette annonce", code="announcement_response_required")
    now = datetime.now(UTC)
    r.seen_at = r.seen_at or now
    r.acknowledged_at = r.acknowledged_at or now
    if answer:
        first = r.responded_at is None
        r.response, r.responded_at = answer, now
        if first and a.author_id:
            notify(db, p.tenant_id, [a.author_id], kind="announcement_reply", title=f"Réponse à « {a.title} »",
                   body=f"{p.user.full_name} : {answer[:400]}", link=f"/announcements?id={a.id}", email=False)
    db.commit()
    return {"ok": True}


@router.get("/announcements/received")
def received(p: Principal = Depends(require()), db: Session = Depends(get_db, scope="function")) -> list[dict[str, Any]]:
    rows = db.execute(select(Announcement, AnnouncementRecipient).join(AnnouncementRecipient)
                      .where(AnnouncementRecipient.tenant_id == p.tenant_id, AnnouncementRecipient.user_id == p.user.id)
                      .order_by(Announcement.created_at.desc()).limit(200)).all()
    names = _names(db, {a.author_id for a, _ in rows if a.author_id})
    return [{**_summary(a, names.get(a.author_id, (None,))[0]),  # type: ignore[arg-type]
             "acknowledged_at": r.acknowledged_at, "my_response": r.response, "responded_at": r.responded_at} for a, r in rows]


@router.get("/announcements/sent")
def sent(p: Principal = Depends(require()), db: Session = Depends(get_db, scope="function")) -> list[dict[str, Any]]:
    stmt = select(Announcement).where(Announcement.tenant_id == p.tenant_id)
    if not p.can(ADMIN):
        stmt = stmt.where(Announcement.author_id == p.user.id)
    items = list(db.scalars(stmt.order_by(Announcement.created_at.desc()).limit(200)))
    stats = _stats(db, [a.id for a in items])
    names = _names(db, {a.author_id for a in items if a.author_id})
    return [_summary(a, names.get(a.author_id, (None,))[0], stats.get(a.id)) for a in items]  # type: ignore[arg-type]


@router.get("/announcements/{announcement_id}")
def detail(announcement_id: uuid.UUID, p: Principal = Depends(require()), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    a = _get(db, p, announcement_id)
    _manage(p, a)
    recs = list(db.scalars(select(AnnouncementRecipient).where(AnnouncementRecipient.announcement_id == a.id)))
    names = _names(db, {r.user_id for r in recs} | ({a.author_id} if a.author_id else set()))
    out = _summary(a, names.get(a.author_id, (None,))[0], _stats(db, [a.id]).get(a.id))  # type: ignore[arg-type]
    out["recipients"] = sorted(
        ({"user_id": str(r.user_id), "full_name": names.get(r.user_id, ("?", ""))[0], "email": names.get(r.user_id, ("", ""))[1],
          "seen_at": r.seen_at, "acknowledged_at": r.acknowledged_at, "response": r.response, "responded_at": r.responded_at}
         for r in recs), key=lambda x: (x["responded_at"] is None, x["acknowledged_at"] is None, x["full_name"].lower()))
    return out


@router.post("/announcements/{announcement_id}/close")
def close(announcement_id: uuid.UUID, p: Principal = Depends(require()), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    a = _get(db, p, announcement_id)
    _manage(p, a)
    if a.status != "closed":
        a.status, a.closed_at = "closed", datetime.now(UTC)
        p.audit(db, "announcement.close", resource_type="announcement", resource_id=a.id)
        db.commit()
    return _summary(a, None, _stats(db, [a.id]).get(a.id))
