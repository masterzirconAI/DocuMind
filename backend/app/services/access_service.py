"""Account access management (Pilot and tenant administrators): reset passwords, revoke sessions."""

from __future__ import annotations

import secrets
import string
import uuid
from datetime import UTC, datetime

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models import User, UserSession
from app.security.crypto import hash_password, validate_password_strength


def temporary_password() -> str:
    """16 chars with every character class, so it passes the password policy."""
    alphabet = string.ascii_letters + string.digits + "!@#$%*-_"
    while True:
        pwd = "".join(secrets.choice(alphabet) for _ in range(16))
        if (any(c.islower() for c in pwd) and any(c.isupper() for c in pwd) and any(c.isdigit() for c in pwd)
                and any(c in "!@#$%*-_" for c in pwd)):
            return pwd


def revoke_sessions(db: Session, user_id: uuid.UUID) -> int:
    res = db.execute(update(UserSession).where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
                     .values(revoked_at=datetime.now(UTC)))
    return res.rowcount or 0


def reset_password(db: Session, user: User, *, new_password: str | None = None) -> str:
    """Set a new password (given or generated), force a change at next login and sign the user out everywhere."""
    password = new_password or temporary_password()
    validate_password_strength(password)
    user.password_hash = hash_password(password)
    user.password_changed_at = datetime.now(UTC)
    user.must_change_password = True
    revoke_sessions(db, user.id)
    db.flush()
    return password


def find_user(db: Session, user_id: uuid.UUID) -> User | None:
    return db.scalar(select(User).where(User.id == user_id))
