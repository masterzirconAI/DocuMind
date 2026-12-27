"""Single-use e-mail links: invitations (set your password) and password resets."""

from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import ValidationFailed
from app.models import ActionToken, MembershipStatus, Tenant, User, UserTenant

TTL = {"invite": timedelta(days=7), "reset": timedelta(hours=2)}


def _hash(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def issue(db: Session, user: User, purpose: str, tenant_id: uuid.UUID | None = None) -> str:
    """Creates a token (previous unused tokens of the same purpose are invalidated) and returns the raw value."""
    now = datetime.now(UTC)
    db.execute(update(ActionToken).where(ActionToken.user_id == user.id, ActionToken.purpose == purpose,
                                         ActionToken.used_at.is_(None)).values(used_at=now))
    raw = secrets.token_urlsafe(32)
    db.add(ActionToken(user_id=user.id, tenant_id=tenant_id, purpose=purpose, token_hash=_hash(raw), expires_at=now + TTL[purpose]))
    db.flush()
    return raw


def link(purpose: str, raw: str) -> str:
    base = get_settings().public_app_url.rstrip("/")
    return f"{base}/{'invitation' if purpose == 'invite' else 'reset-password'}/{raw}"


def peek(db: Session, raw: str) -> ActionToken:
    t = db.scalar(select(ActionToken).where(ActionToken.token_hash == _hash(raw)))
    if t is None or t.purpose not in TTL or t.used_at is not None or t.expires_at <= datetime.now(UTC):
        raise ValidationFailed("This link is invalid or has expired", code="invalid_token")
    return t


def consume(db: Session, raw: str, password: str) -> User:
    from app.security.crypto import hash_password, validate_password_strength
    from app.services.access_service import revoke_sessions

    t = peek(db, raw)
    validate_password_strength(password)
    user = db.get(User, t.user_id)
    assert user is not None
    user.password_hash = hash_password(password)
    user.password_changed_at = datetime.now(UTC)
    user.must_change_password = False
    t.used_at = datetime.now(UTC)
    if t.purpose == "invite":  # pending memberships become active
        db.execute(update(UserTenant).where(UserTenant.user_id == user.id, UserTenant.status == MembershipStatus.invited)
                   .values(status=MembershipStatus.active))
    else:
        revoke_sessions(db, user.id)
    db.flush()
    return user


def send_invitation(db: Session, user: User, tenant_id: uuid.UUID | None, inviter: str | None) -> dict[str, str | None]:
    """E-mails the invitation if SMTP is configured; otherwise returns the link so the inviter can pass it on."""
    from app.services.notification_service import email_configured

    raw = issue(db, user, "invite", tenant_id)
    url = link("invite", raw)
    org = db.get(Tenant, tenant_id).name if tenant_id else "Doctasens AI"
    if email_configured():
        from app.workers.celery_app import enqueue_email

        enqueue_email(user.email, f"Invitation à rejoindre {org} sur Doctasens AI",
                      f"Bonjour {user.full_name},\n\n{inviter or 'Un administrateur'} vous invite à rejoindre {org}.\n"
                      f"Choisissez votre mot de passe (lien valable 7 jours) :\n{url}\n", tenant_id=tenant_id)
        return {"invitation_status": "sent", "invitation_link": None}
    return {"invitation_status": "not_configured", "invitation_link": url}


def send_reset(db: Session, email: str) -> None:
    """Always silent towards the caller (no account enumeration)."""
    from app.services.notification_service import email_configured

    user = db.scalar(select(User).where(User.email == email.strip().lower(), User.is_active.is_(True)))
    if user is None or not email_configured():
        return
    raw = issue(db, user, "reset")
    from app.workers.celery_app import enqueue_email

    enqueue_email(user.email, "Réinitialisation de votre mot de passe Doctasens AI",
                  f"Bonjour {user.full_name},\n\nPour choisir un nouveau mot de passe (lien valable 2 heures) :\n"
                  f"{link('reset', raw)}\n\nSi vous n'êtes pas à l'origine de cette demande, ignorez ce message.")
