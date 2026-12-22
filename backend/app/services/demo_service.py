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
