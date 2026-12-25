"""Pilot controls: modules (components / connectors) per tenant and licences (pack + extra grants).

* **Modules**: a tenant gets its pack's modules at provisioning; the Pilot can then switch any module
  on or off for that tenant. Fine-grained modules inherit from their family when not set explicitly
  (``connector.imap`` → ``connectors``, ``lina`` → ``ai``…), so a pack that includes ``connectors``
  enables every connector unless the Pilot disables one.
* **Licences**: effective quota = pack value + active extra grants (not revoked, not expired). The
  ``tenant_quotas`` rows are recomputed whenever the pack or a grant changes (and hourly for expiries).
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from fastapi import Depends
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.errors import Forbidden, ValidationFailed
from app.database.session import get_db, session_scope
from app.models import LicenseGrant, SubscriptionPlan, Tenant, TenantModule, TenantQuota

MODULES: dict[str, dict[str, Any]] = {
    "ged": {"label": "GED (documents, dossiers, versions)", "group": "Socle"},
    "ocr": {"label": "OCR", "group": "Socle"},
    "search": {"label": "Recherche avancée", "group": "Socle"},
    "sharing": {"label": "Partage externe", "group": "Collaboration"},
    "workflows": {"label": "Workflows de validation", "group": "Collaboration"},
    "signature": {"label": "Signature électronique", "group": "Collaboration", "parent": "ged"},
    "ai": {"label": "IA (classification, extraction, découpage)", "group": "Intelligence"},
    "lina": {"label": "Assistant Lina et recherche sémantique", "group": "Intelligence", "parent": "ai"},
    "connectors": {"label": "Connecteurs et intégrations (famille)", "group": "Intégrations"},
    "connector.imap": {"label": "Connecteur boîte e-mail (IMAP)", "group": "Intégrations", "parent": "connectors"},
    "connector.sharepoint": {"label": "Connecteur SharePoint / OneDrive", "group": "Intégrations", "parent": "connectors"},
    "connector.watched_folder": {"label": "Connecteur dossier surveillé", "group": "Intégrations", "parent": "connectors"},
    "connector.s3": {"label": "Connecteur Amazon S3 / compatible", "group": "Intégrations", "parent": "connectors"},
    "connector.azure_blob": {"label": "Connecteur Azure Blob Storage", "group": "Intégrations", "parent": "connectors"},
    "connector.google_drive": {"label": "Connecteur Google Drive", "group": "Intégrations", "parent": "connectors"},
    "connector.sftp": {"label": "Connecteur SFTP", "group": "Intégrations", "parent": "connectors"},
    "connector.onedrive": {"label": "Import OneDrive (personne)", "group": "Intégrations", "parent": "connectors"},
    "connector.sharepoint_library": {"label": "Import bibliothèque SharePoint", "group": "Intégrations", "parent": "connectors"},
    "connector.sharepoint_list": {"label": "Import liste SharePoint → référentiel", "group": "Intégrations", "parent": "connectors"},
    "connector.outlook": {"label": "Import boîte Microsoft 365 / Outlook", "group": "Intégrations", "parent": "connectors"},
    "connector.http_files": {"label": "Import API HTTPS (fichiers)", "group": "Intégrations", "parent": "connectors"},
    "connector.http_records": {"label": "Import API HTTPS (données)", "group": "Intégrations", "parent": "connectors"},
    "api": {"label": "API publique (clés d'API)", "group": "Intégrations", "parent": "connectors"},
    "webhooks": {"label": "Webhooks", "group": "Intégrations", "parent": "connectors"},
    "projects": {"label": "Projets", "group": "Métier"},
    "reporting": {"label": "Reporting", "group": "Métier"},
    "sso": {"label": "SSO (Entra ID, SAML)", "group": "Sécurité"},
    "support": {"label": "Support (tickets d'anomalie)", "group": "Services"},
    "victor": {"label": "Victor — assistant orchestrateur", "group": "Intelligence", "parent": "ai"},
    "agents": {"label": "IA agentique (agents spécialisés coordonnés par Victor)", "group": "Intelligence", "parent": "ai"},
}
METRICS = {"users": "Utilisateurs", "storage_bytes": "Stockage (octets)", "ai_credits_monthly": "Crédits IA / mois"}


# ------------------------------------------------------------------ modules
def enabled_modules(db: Session, tenant_id: uuid.UUID) -> dict[str, bool]:
    rows = {m.module: m.enabled for m in db.scalars(select(TenantModule).where(TenantModule.tenant_id == tenant_id))}
    out: dict[str, bool] = {}
    for code, spec in MODULES.items():
        if code in rows:
            out[code] = rows[code]
        elif spec.get("parent"):
            out[code] = rows.get(spec["parent"], False)
        else:
            out[code] = False
    return out


def module_enabled(db: Session, tenant_id: uuid.UUID, module: str) -> bool:
    return enabled_modules(db, tenant_id).get(module, False)


def check_module(db: Session, tenant_id: uuid.UUID, module: str) -> None:
    if not module_enabled(db, tenant_id, module):
        label = MODULES.get(module, {}).get("label", module)
        raise Forbidden(f"Le module « {label} » n'est pas inclus dans l'abonnement de votre organisation",
                        code="module_disabled", details={"module": module})


def require_module(module: str) -> Callable[..., None]:
    """FastAPI dependency: the caller's tenant must have ``module`` enabled."""
    from app.security.context import Principal, get_principal

    def _dep(p: Principal = Depends(get_principal), db: Session = Depends(get_db, scope="function")) -> None:
        check_module(db, p.tenant_id, module)
        from app.services import user_admin_service

        if p.user.platform_role is None and not user_admin_service.holds_licence(db, p.tenant_id, p.user.id, module):
            label = MODULES.get(module, {}).get("label", module)
            raise Forbidden(f"Vous n'avez pas de licence « {label} ». Demandez-la à votre administrateur.",
                            code="module_licence_required", details={"module": module})

    return _dep


def set_modules(db: Session, tenant_id: uuid.UUID, changes: dict[str, bool]) -> dict[str, bool]:
    unknown = [m for m in changes if m not in MODULES]
    if unknown:
        raise ValidationFailed("Unknown modules", details={"modules": unknown}, code="unknown_module")
    rows = {m.module: m for m in db.scalars(select(TenantModule).where(TenantModule.tenant_id == tenant_id))}
    for code, enabled in changes.items():
        if code in rows:
            rows[code].enabled = enabled
        else:
            db.add(TenantModule(tenant_id=tenant_id, module=code, enabled=enabled))
    db.flush()
    return enabled_modules(db, tenant_id)


# ------------------------------------------------------------------ licences
def _active_grants(db: Session, tenant_id: uuid.UUID, now: datetime | None = None) -> list[LicenseGrant]:
    now = now or datetime.now(UTC)
    return list(db.scalars(select(LicenseGrant).where(
        LicenseGrant.tenant_id == tenant_id, LicenseGrant.revoked_at.is_(None),
        or_(LicenseGrant.expires_at.is_(None), LicenseGrant.expires_at > now))))


def base_quotas(plan: SubscriptionPlan | None) -> dict[str, int]:
    if plan is None:
        return {"users": 0, "storage_bytes": 0, "ai_credits_monthly": 0}
    return {"users": plan.max_users, "storage_bytes": plan.max_storage_bytes, "ai_credits_monthly": plan.monthly_ai_credits}


def recompute_quotas(db: Session, tenant: Tenant) -> dict[str, int]:
    effective = base_quotas(tenant.plan)
    for g in _active_grants(db, tenant.id):
        effective[g.metric] = effective.get(g.metric, 0) + int(g.quantity)
    rows = {q.metric: q for q in db.scalars(select(TenantQuota).where(TenantQuota.tenant_id == tenant.id))}
    for metric, value in effective.items():
        if metric in rows:
            rows[metric].limit_value = value
        else:
            db.add(TenantQuota(tenant_id=tenant.id, metric=metric, limit_value=value))
    db.flush()
    return effective


def change_plan(db: Session, tenant: Tenant, plan: SubscriptionPlan, *, reset_modules: bool = True) -> None:
    tenant.plan_id = plan.id
    db.flush()
    db.refresh(tenant, ["plan"])
    if reset_modules:  # the new pack's modules; explicit Pilot overrides are dropped
        for m in db.scalars(select(TenantModule).where(TenantModule.tenant_id == tenant.id)):
            db.delete(m)
        db.flush()
        for code in plan.modules:
            db.add(TenantModule(tenant_id=tenant.id, module=code, enabled=True))
    recompute_quotas(db, tenant)


def grant(db: Session, tenant: Tenant, *, metric: str, quantity: int, reason: str | None,
          expires_at: datetime | None, granted_by: uuid.UUID) -> LicenseGrant:
    if metric not in METRICS:
        raise ValidationFailed(f"Unknown metric '{metric}'", code="invalid_metric")
    if quantity <= 0:
        raise ValidationFailed("Quantity must be positive", code="invalid_quantity")
    if expires_at is not None and expires_at <= datetime.now(UTC):
        raise ValidationFailed("The expiry date must be in the future", code="invalid_expiry")
    g = LicenseGrant(tenant_id=tenant.id, metric=metric, quantity=quantity, reason=reason, expires_at=expires_at,
                     granted_by=granted_by)
    db.add(g)
    db.flush()
    recompute_quotas(db, tenant)
    return g


def refresh_all() -> int:
    """Hourly: recompute every tenant's quotas so expired grants stop counting."""
    with session_scope(bypass_rls=True) as db:
        tenants = list(db.scalars(select(Tenant)))
        for t in tenants:
            recompute_quotas(db, t)
    return len(tenants)


def licence_view(db: Session, tenant: Tenant) -> dict[str, Any]:
    from app.services.tenant_service import tenant_usage

    usage = tenant_usage(db, tenant.id)
    base = base_quotas(tenant.plan)
    quotas = {q.metric: q.limit_value for q in db.scalars(select(TenantQuota).where(TenantQuota.tenant_id == tenant.id))}
    grants = db.scalars(select(LicenseGrant).where(LicenseGrant.tenant_id == tenant.id)
                        .order_by(LicenseGrant.created_at.desc())).all()
    now = datetime.now(UTC)
    return {
        "plan": {"code": tenant.plan.code, "name": tenant.plan.name} if tenant.plan else None,
        "metrics": [{"metric": m, "label": label, "included": base.get(m, 0), "limit": quotas.get(m, base.get(m, 0)),
                     "extra": quotas.get(m, base.get(m, 0)) - base.get(m, 0), "used": usage.get(m)}
                    for m, label in METRICS.items()],
        "grants": [{"id": str(g.id), "metric": g.metric, "quantity": g.quantity, "reason": g.reason,
                    "expires_at": g.expires_at, "revoked_at": g.revoked_at, "created_at": g.created_at,
                    "status": "revoked" if g.revoked_at else "expired" if g.expires_at and g.expires_at <= now else "active"}
                   for g in grants],
    }
