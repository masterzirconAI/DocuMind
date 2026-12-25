"""Public, unauthenticated information for the "About" page: the offers actually configured on the platform."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.session import get_db, set_session_tenant
from app.models import ModulePrice, SubscriptionPlan
from app.services.license_service import MODULES

router = APIRouter(prefix="/public", tags=["Public"])


@router.get("/offers")
def offers(db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    """Active plans (with their limits and modules) and the module price list set by the Pilot. Prices that have
    not been set are not shown: the page then says "on quotation" rather than inventing a figure."""
    set_session_tenant(db, None, bypass_rls=True)
    plans = db.scalars(select(SubscriptionPlan).where(SubscriptionPlan.is_active).order_by(SubscriptionPlan.max_users)).all()
    prices = db.scalars(select(ModulePrice).where(ModulePrice.is_active)).all()
    s = get_settings()
    return {
        "plans": [{"code": p.code, "name": p.name, "description": p.description, "max_users": p.max_users,
                   "max_storage_bytes": p.max_storage_bytes, "monthly_ai_credits": p.monthly_ai_credits,
                   "modules": [{"code": m, "label": MODULES.get(m, {}).get("label", m)} for m in p.modules]}
                  for p in plans if p.code != "demo"],
        "module_prices": [{"module": mp.module, "label": MODULES.get(mp.module, {}).get("label", mp.module),
                           "billing_mode": mp.billing_mode, "unit_price_cents": mp.unit_price_cents, "currency": mp.currency}
                          for mp in prices],
        "demo": {"enabled": s.demo_signup_enabled, "days": s.demo_trial_days},
    }
