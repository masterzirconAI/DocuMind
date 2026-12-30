"""Creates demonstration organisations, their accounts and roles (idempotent).

    python seed_demo_tenants.py data.json

data.json: [{"name", "slug", "plan", "users": [{"email", "full_name", "role", "password"}]}] — the first user is the
organisation's administrator. Existing organisations and accounts are kept as they are (passwords untouched); missing
memberships and roles are added. Passwords are never printed."""
import json
import sys
from datetime import UTC, datetime

from sqlalchemy import select

from app.database.session import session_scope
from app.models import Role, Tenant, User, UserRole, UserTenant
from app.models.identity import MembershipStatus
from app.security.crypto import hash_password, validate_password_strength
from app.services import tenant_service

data = json.load(open(sys.argv[1], encoding="utf-8"))
with session_scope(bypass_rls=True) as db:
    tenant_service.ensure_platform_defaults(db)
    for org in data:
        admin = org["users"][0]
        tenant = db.scalar(select(Tenant).where(Tenant.slug == org["slug"]))
        if tenant is None:
            tenant = tenant_service.provision_tenant(db, name=org["name"], slug=org["slug"], plan_code=org["plan"],
                                                     admin_email=admin["email"], admin_full_name=admin["full_name"],
                                                     admin_password=admin["password"]).tenant
            print(f"Organisation creee : {org['name']} ({org['slug']})")
        else:
            print(f"Organisation existante : {org['name']} ({org['slug']})")
        roles = {r.code: r for r in db.scalars(select(Role).where(Role.tenant_id == tenant.id))}
        for u in org["users"]:
            email = u["email"].lower()
            user = db.scalar(select(User).where(User.email == email))
            if user is None:
                validate_password_strength(u["password"])
                user = User(email=email, full_name=u["full_name"], password_hash=hash_password(u["password"]),
                            password_changed_at=datetime.now(UTC))
                db.add(user)
                db.flush()
            if db.scalar(select(UserTenant).where(UserTenant.tenant_id == tenant.id, UserTenant.user_id == user.id)) is None:
                db.add(UserTenant(tenant_id=tenant.id, user_id=user.id, status=MembershipStatus.active))
            role = roles[u["role"]]
            if db.scalar(select(UserRole).where(UserRole.tenant_id == tenant.id, UserRole.user_id == user.id,
                                                UserRole.role_id == role.id)) is None:
                db.add(UserRole(tenant_id=tenant.id, user_id=user.id, role_id=role.id))
            print(f"  {email:<42} {role.name}")
        db.flush()
print("Jeu de donnees pret.")
