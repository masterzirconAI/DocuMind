"""Local only: creates a Pilot (platform super admin) account.

Environment: PILOT_EMAIL, PILOT_PREVIOUS_EMAIL (optional, renames that account), PILOT_RESET_PASSWORD=1 (fixed
local demo profiles: always reset to PILOT_PASSWORD), PILOT_PASSWORD, PILOT_NAME (optional), PILOT_FORCE_CHANGE ("1" by default: the password
must be changed at first sign-in; "0" keeps it). An existing account keeps the password its owner chose."""
import os
from datetime import UTC, datetime

from sqlalchemy import select

from app.database.session import session_scope
from app.models import User
from app.models.identity import PlatformRole
from app.security.crypto import hash_password

email, password = os.environ["PILOT_EMAIL"].strip().lower(), os.environ["PILOT_PASSWORD"]
name = os.environ.get("PILOT_NAME") or "Pilote"
force = os.environ.get("PILOT_FORCE_CHANGE", "1") != "0"
previous = (os.environ.get("PILOT_PREVIOUS_EMAIL") or "").strip().lower()
reset = os.environ.get("PILOT_RESET_PASSWORD") == "1"  # fixed demo profiles: always back to the given password
with session_scope(bypass_rls=True) as db:
    user = db.scalar(select(User).where(User.email == email))
    if user is None and previous:
        user = db.scalar(select(User).where(User.email == previous))
        if user is not None:  # same account, new address
            user.email = email
            print(f"Compte Pilote {previous} renomme en {email}.")
    if user is None:
        db.add(User(email=email, full_name=name, password_hash=hash_password(password),
                    platform_role=PlatformRole.super_admin, password_changed_at=datetime.now(UTC),
                    must_change_password=force))
        print(f"Compte Pilote {email} cree.")
    elif reset:
        user.platform_role, user.is_active = PlatformRole.super_admin, True
        user.password_hash, user.must_change_password = hash_password(password), False
        print(f"Compte Pilote {email} pret.")
    elif user.must_change_password:
        user.platform_role = PlatformRole.super_admin
        user.password_hash = hash_password(password)
        print(f"Compte Pilote {email} pret (mot de passe temporaire).")
    else:
        user.platform_role = PlatformRole.super_admin
        print(f"Compte Pilote {email} deja actif : mot de passe actuel conserve.")
