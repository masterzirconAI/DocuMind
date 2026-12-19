"""Local only: creates or resets the Pilot (super admin) account, forced password change at first login."""
import os
from datetime import UTC, datetime

from sqlalchemy import select

from app.database.session import session_scope
from app.models import User
from app.models.identity import PlatformRole
from app.security.crypto import hash_password

email, password = os.environ["PILOT_EMAIL"].lower(), os.environ["PILOT_PASSWORD"]
with session_scope(bypass_rls=True) as db:
    user = db.scalar(select(User).where(User.email == email))
    if user is None:
        db.add(User(email=email, full_name="Yassine Elhif", password_hash=hash_password(password),
                    platform_role=PlatformRole.super_admin, password_changed_at=datetime.now(UTC),
                    must_change_password=True))
        print("Compte Pilote cree.")
    elif user.must_change_password:
        user.platform_role = PlatformRole.super_admin
        user.password_hash = hash_password(password)
        print("Compte Pilote pret (mot de passe temporaire).")
    else:
        user.platform_role = PlatformRole.super_admin
        print("Compte Pilote deja actif : votre mot de passe actuel est conserve.")
