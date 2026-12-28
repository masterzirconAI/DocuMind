"""Self-service free demo: a visitor creates their own organisation from the login page.

The organisation is provisioned on the "demo" plan, the visitor becomes its administrator, and the organisation
carries a trial end date (default 3 days). Past that date, login and every API call for that organisation are
refused with code "demo_expired" until the Pilot extends or converts it.
"""

from __future__ import annotations

import re
import secrets
import unicodedata
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import Conflict, Forbidden, NotFound, ValidationFailed
from app.core.rate_limit import hit
from app.models import SubscriptionPlan, Tenant, TenantModule, TenantQuota, User
from app.services import tenant_service

DEMO_PLAN = "demo"
# A demo opens every module, within limits that are enough to try the product seriously.
DEMO_LIMITS = {"users": 5, "storage_bytes": 2 * 1024**3, "ai_credits_monthly": 500, "documents": 500}
EXTEND_DAYS = 3
SELF_EXTENSIONS_KEY = "demo.self_extensions"
MAX_SELF_EXTENSIONS = 1


def is_pro_email(email: str) -> bool:
    from app.services import domain_service

    return domain_service.domain_of(email) not in domain_service.PUBLIC_DOMAINS


def demo_of_domain(db: Session, email: str) -> Tenant | None:
    """The demo organisation already created by someone of the same company domain (pro addresses only)."""
    from app.models import UserTenant

    if not is_pro_email(email):
        return None
    from app.services import domain_service

    domain = domain_service.domain_of(email)
    return db.scalar(select(Tenant).join(UserTenant, UserTenant.tenant_id == Tenant.id).join(User, User.id == UserTenant.user_id)
                     .where(User.email.like(f"%@{domain}"), Tenant.trial_ends_at.is_not(None))
                     .order_by(Tenant.created_at.desc()).limit(1))


def _mask(email: str) -> str:
    local, _, dom = email.partition("@")
    return f"{local[:1]}{'•' * max(2, len(local) - 1)}@{dom}"


def _admin_emails(db: Session, tenant: Tenant) -> list[str]:
    from app.models import Role, UserRole

    return list(db.scalars(select(User.email).join(UserRole, UserRole.user_id == User.id).join(Role, Role.id == UserRole.role_id)
                           .where(UserRole.tenant_id == tenant.id, Role.code == "tenant_admin", User.is_active.is_(True))))


def _self_extensions(db: Session, tenant: Tenant) -> int:
    from app.services.ai_service import get_setting

    try:
        return int(get_setting(db, tenant.id, SELF_EXTENSIONS_KEY, 0) or 0)
    except (TypeError, ValueError):
        return 0


def check(db: Session, *, email: str, organisation: str | None = None) -> dict:
    """Before creating a demo: is the address free, and did the company already have a demo?"""
    email = email.strip().lower()
    if db.scalar(select(User.id).where(User.email == email)):
        return {"status": "email_taken"}
    from app.services import domain_service

    if domain_service.owner_of(email) is not None:
        return {"status": "domain_claimed"}
    existing = demo_of_domain(db, email)
    if existing is not None:
        admins = _admin_emails(db, existing)
        return {"status": "organisation_had_demo", "organisation": existing.name,
                "trial_ends_at": existing.trial_ends_at.isoformat() if existing.trial_ends_at else None,
                "expired": existing.trial_expired, "admin": _mask(admins[0]) if admins else None,
                "can_extend": _self_extensions(db, existing) < MAX_SELF_EXTENSIONS, "extend_days": EXTEND_DAYS}
    return {"status": "ok", "pro": is_pro_email(email)}


def extend_by_colleague(db: Session, *, email: str, ip: str | None) -> Tenant:
    """A person of the same company asks to prolong the organisation's demo by 3 days (once, without an account).
    It gives them no access: the organisation's administrators are told and can invite them."""
    s = get_settings()
    hit(f"demo_extend:ip:{ip}", s.demo_signup_per_hour, window_seconds=3600)
    tenant = demo_of_domain(db, email.strip().lower())
    if tenant is None:
        raise NotFound("Aucune démo trouvée pour cette organisation", code="no_demo")
    done = _self_extensions(db, tenant)
    if done >= MAX_SELF_EXTENSIONS:
        raise Conflict("La démo de votre organisation a déjà été prolongée : contactez-nous pour aller plus loin",
                       code="already_extended")
    change_trial(db, tenant.id, extend_days=EXTEND_DAYS, convert_plan=None)
    from app.models import TenantSetting

    row = db.scalar(select(TenantSetting).where(TenantSetting.tenant_id == tenant.id, TenantSetting.key == SELF_EXTENSIONS_KEY))
    if row is None:
        db.add(TenantSetting(tenant_id=tenant.id, key=SELF_EXTENSIONS_KEY, value=done + 1))
    else:
        row.value = done + 1
    from app.models import Role, UserRole
    from app.services.notification_service import notify

    admin_ids = list(db.scalars(select(UserRole.user_id).join(Role, Role.id == UserRole.role_id)
                                .where(UserRole.tenant_id == tenant.id, Role.code == "tenant_admin")))
    end = tenant.trial_ends_at.astimezone(UTC).strftime("%d/%m/%Y %H:%M UTC") if tenant.trial_ends_at else ""
    notify(db, tenant.id, admin_ids, kind="demo_extended", title=f"Démo prolongée de {EXTEND_DAYS} jours",
           body=f"{email} (même domaine que votre organisation) a prolongé la démo jusqu'au {end}. "
                "Invitez cette personne depuis Utilisateurs si elle doit y accéder.", link="/admin/users")
    db.flush()
    return tenant


def open_all_modules(db: Session, tenant: Tenant) -> None:
    """Demo: every module enabled, usage limits applied, external sharing switched on so it can be tried."""
    from app.models import TenantSetting
    from app.services.license_service import MODULES

    have = {m.module: m for m in db.scalars(select(TenantModule).where(TenantModule.tenant_id == tenant.id))}
    for code in MODULES:
        if code in have:
            have[code].enabled = True
        else:
            db.add(TenantModule(tenant_id=tenant.id, module=code, enabled=True))
    quotas = {q.metric: q for q in db.scalars(select(TenantQuota).where(TenantQuota.tenant_id == tenant.id))}
    for metric, limit in DEMO_LIMITS.items():
        if metric in quotas:
            quotas[metric].limit_value = limit
        else:
            db.add(TenantQuota(tenant_id=tenant.id, metric=metric, limit_value=limit))
    db.add(TenantSetting(tenant_id=tenant.id, key="sharing.external_enabled", value=True))
    db.flush()


def _slug(organisation: str) -> str:
    base = unicodedata.normalize("NFKD", organisation).encode("ascii", "ignore").decode().lower()
    base = re.sub(r"[^a-z0-9]+", "-", base).strip("-")[:40].strip("-") or "demo"
    if len(base) < 3:
        base = f"demo-{base}"
    return f"{base}-{secrets.token_hex(2)}"


def signup(db: Session, *, full_name: str, email: str, organisation: str, password: str,
           ip: str | None) -> tuple[Tenant, User]:
    """Must be called with a bypass-RLS session. Creates organisation + administrator + demo licence."""
    s = get_settings()
    if not s.demo_signup_enabled:
        raise Forbidden("Free demos are not available at the moment", code="demo_disabled")
    hit(f"demo_signup:ip:{ip}", s.demo_signup_per_hour, window_seconds=3600)
    email = email.strip().lower()
    if db.scalar(select(User.id).where(User.email == email)):
        raise Conflict("An account already exists with this e-mail", code="email_taken")
    from app.services import domain_service

    if domain_service.owner_of(email) is not None:
        raise Conflict("Your organisation already uses Doctasens AI: ask its administrator for access",
                       code="domain_claimed")
    if demo_of_domain(db, email) is not None:
        raise Conflict("Votre organisation a déjà eu une démo", code="organisation_had_demo")
    if len(organisation.strip()) < 2:
        raise ValidationFailed("Organisation name is required", code="organisation_required")
    slug = _slug(organisation)
    while db.scalar(select(Tenant.id).where(Tenant.slug == slug)):
        slug = _slug(organisation)
    result = tenant_service.provision_tenant(
        db, name=organisation.strip()[:200], slug=slug, plan_code=DEMO_PLAN, admin_email=email,
        admin_full_name=full_name.strip()[:200], admin_password=password,
    )
    result.tenant.trial_ends_at = datetime.now(UTC) + timedelta(days=s.demo_trial_days)
    open_all_modules(db, result.tenant)
    db.flush()
    return result.tenant, result.admin


def welcome_text(tenant: Tenant, user: User) -> str:
    end = tenant.trial_ends_at.astimezone(UTC).strftime("%d/%m/%Y à %H:%M UTC") if tenant.trial_ends_at else ""
    return (f"Bonjour {user.full_name},\n\n"
            f"Votre démo gratuite Doctasens AI pour « {tenant.name} » est prête. Vous en êtes l'administrateur.\n"
            f"Elle reste active jusqu'au {end}.\n\n"
            f"Connexion : {get_settings().public_app_url}/login\n\n"
            "Pour continuer après cette date, répondez simplement à ce message.\n\n— L'équipe Doctasens AI")


def change_trial(db: Session, tenant_id: uuid.UUID, *, extend_days: int | None, convert_plan: str | None) -> Tenant:
    """Pilot: extend a demo (counted from now if it already ended) or turn it into a regular customer."""
    tenant = db.get(Tenant, tenant_id)
    if tenant is None:
        raise NotFound("Tenant not found")
    if convert_plan:
        plan = db.scalar(select(SubscriptionPlan).where(SubscriptionPlan.code == convert_plan,
                                                        SubscriptionPlan.is_active))
        if plan is None or plan.code == DEMO_PLAN:
            raise ValidationFailed("Choose a paid plan to convert this demo", code="invalid_plan")
        tenant.plan_id = plan.id
        tenant.plan = plan
        tenant.trial_ends_at = None
        quotas = {q.metric: q for q in db.scalars(select(TenantQuota).where(TenantQuota.tenant_id == tenant.id))}
        if "documents" in quotas:  # the demo's document cap does not survive the conversion
            db.delete(quotas.pop("documents"))
        for metric, limit in (("users", plan.max_users), ("storage_bytes", plan.max_storage_bytes),
                              ("ai_credits_monthly", plan.monthly_ai_credits)):
            if metric in quotas:
                quotas[metric].limit_value = max(quotas[metric].limit_value, limit)
            else:
                db.add(TenantQuota(tenant_id=tenant.id, metric=metric, limit_value=limit))
        have = {m.module: m for m in db.scalars(select(TenantModule).where(TenantModule.tenant_id == tenant.id))}
        for module in plan.modules:
            if module in have:
                have[module].enabled = True
            else:
                db.add(TenantModule(tenant_id=tenant.id, module=module, enabled=True))
    elif extend_days:
        if tenant.trial_ends_at is None:
            raise ValidationFailed("This organisation is not a demo", code="not_a_demo")
        start = max(tenant.trial_ends_at, datetime.now(UTC))
        tenant.trial_ends_at = start + timedelta(days=extend_days)
    else:
        raise ValidationFailed("Nothing to change")
    db.flush()
    return tenant
