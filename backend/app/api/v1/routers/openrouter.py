"""OpenRouter: the Pilot's platform settings (keys, free / paid models, scan, budgets) and each organisation's choices."""
from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.errors import NotFound, ValidationFailed
from app.database.session import get_db, set_session_tenant
from app.security.context import Principal, require, require_platform
from app.services import ai_router, ai_service
from app.services import free_pool_service as pool
from app.services import openrouter_service as orr

router = APIRouter(tags=["openrouter"])


# ------------------------------------------------------------------ Pilot
@router.get("/platform/openrouter")
def pilot_get(_: Principal = Depends(require_platform("platform:read")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    set_session_tenant(db, None, bypass_rls=True)
    return {**orr.public_config(db), "usage": orr.usage_summary(db), **_router_view(db)}


def _router_view(db: Session) -> dict[str, Any]:
    cfg = orr.config(db)
    st = orr.state(db)
    index = orr.catalog_index(db)
    cat = orr.catalog(db)
    paid = [{**m, "catalog": {k: index[m["id"]].get(k) for k in ("name", "context_length", "max_output", "input_per_mtok",
                                                                    "output_per_mtok", "json", "tools")} if m["id"] in index else None}
            for m in cfg["paid_models"]]
    watched = [m["id"] for m in (st.get("free_models") or [])[:15]] + [m["id"] for m in cfg["paid_models"]]
    watched += [m for m in ai_router.known_models() if m not in watched][:15]
    profiles = {p: orr.free_models(db, None, p) for p in ("extract", "long", "chat")}
    return {"free_pool": pool.public_view(db), "paid_models_view": paid, "catalog_info": {"updated_at": cat.get("updated_at"), "count": cat.get("count", 0)},
            "health": ai_router.health_table(watched), "profiles": profiles, "profile_labels": ai_router.PROFILE_LABELS,
            "feature_caps_default": ai_router.FEATURE_CAPS, "savings": ai_router.savings(30)}


@router.get("/platform/openrouter/catalog")
def pilot_catalog(q: str = "", tier: Literal["all", "free", "paid"] = "all", limit: int = 60,
                  _: Principal = Depends(require_platform("platform:read")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    """The model catalogue filled by the scheduled scan (search by id, name or vendor)."""
    set_session_tenant(db, None, bypass_rls=True)
    cat = orr.catalog(db)
    needle = q.strip().lower()
    rows = [m for m in cat.get("models") or []
            if (tier == "all" or (tier == "free") == bool(m.get("free")))
            and (not needle or needle in m["id"].lower() or needle in str(m.get("name", "")).lower())]
    if tier == "paid":
        rows.sort(key=lambda m: (m.get("input_per_mtok") or 0) + (m.get("output_per_mtok") or 0))
    return {"updated_at": cat.get("updated_at"), "total": len(rows), "models": rows[: max(1, min(limit, 300))]}


class PaidModelIn(BaseModel):
    id: str = Field(min_length=3, max_length=120)
    label: str | None = Field(default=None, max_length=80)
    enabled: bool = True
    roles: list[Literal["interactive", "processing", "long_context"]] = Field(default_factory=lambda: ["interactive"], min_length=1)
    priority: int = Field(default=1, ge=1, le=99)
    max_output: int | None = Field(default=None, ge=128, le=32_000)


class OptimizeIn(BaseModel):
    compact: bool = True
    cache: bool = True
    cache_ttl_hours: int = Field(default=72, ge=1, le=24 * 30)
    feature_caps: dict[str, int] = Field(default_factory=dict)


class PilotIn(BaseModel):
    enabled: bool | None = None
    mode: Literal["default", "everywhere"] | None = None
    free_mode: Literal["auto", "manual"] | None = None
    free_pinned: list[str] | None = Field(default=None, max_length=10)
    max_fallbacks: int | None = Field(default=None, ge=1, le=5)
    paid_model: str | None = Field(default=None, max_length=120)
    paid_fallbacks: list[str] | None = Field(default=None, max_length=4)
    interactive_tier: Literal["paid", "free"] | None = None
    scan_interval_minutes: int | None = Field(default=None, ge=5, le=1440)
    key_check_hours: int | None = Field(default=None, ge=1, le=168)
    max_output_tokens: dict[str, int] | None = None
    context_ratio: float | None = Field(default=None, ge=0.3, le=0.95)
    paid_daily_tokens_per_tenant: int | None = Field(default=None, ge=0, le=100_000_000)
    paid_models: list[PaidModelIn] | None = Field(default=None, max_length=12)
    optimize: OptimizeIn | None = None


@router.put("/platform/openrouter")
def pilot_put(body: PilotIn, p: Principal = Depends(require_platform("platform:administer")),
              db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    set_session_tenant(db, None, bypass_rls=True)
    patch = body.model_dump(exclude_unset=True)
    if "paid_model" in patch and patch["paid_model"] is not None:
        patch["paid_model"] = patch["paid_model"].strip() or None
    if body.paid_models is not None:
        index = orr.catalog_index(db)
        unknown = [m.id for m in body.paid_models if index and m.id not in index]
        if unknown:
            raise ValidationFailed(f"Modèle introuvable dans le catalogue OpenRouter : {', '.join(unknown)}")
        free = [m.id for m in body.paid_models if index.get(m.id, {}).get("free")]
        if free:
            raise ValidationFailed(f"Modèle gratuit, pas payant : {', '.join(free)}")
    if body.optimize is not None:
        patch["optimize"]["feature_caps"] = {k: max(50, min(int(v), 16_000)) for k, v in body.optimize.feature_caps.items()
                                             if k in ai_router.FEATURE_CAPS}
    if "max_output_tokens" in patch and patch["max_output_tokens"] is not None:
        patch["max_output_tokens"] = {k: max(128, min(int(v), 16_000)) for k, v in patch["max_output_tokens"].items() if k in ("free", "paid")}
    orr.save_config(db, patch)
    orr.sync_all_managed(db)
    p.audit(db, "openrouter.configure", resource_type="platform", details={k: v for k, v in patch.items()})
    return {**orr.public_config(db), "usage": orr.usage_summary(db), **_router_view(db)}


class PoolProviderIn(BaseModel):
    enabled: bool | None = None
    key: str | None = Field(default=None, min_length=10, max_length=400)
    remove_key: bool = False


@router.put("/platform/ai-pool/{code}")
def pool_set(code: str, body: PoolProviderIn, p: Principal = Depends(require_platform("platform:administer")),
             db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    """A free provider of the platform: enable / disable, set or remove its key (checked at once)."""
    set_session_tenant(db, None, bypass_rls=True)
    if code not in pool.PROVIDERS:
        raise NotFound("Fournisseur inconnu")
    pool.set_provider(db, code, enabled=body.enabled, key=body.key, remove_key=body.remove_key)
    pool.check(db)
    orr._sync_pool_rows(db)
    p.audit(db, "ai_pool.configure", resource_type="platform",
            details={"provider": code, "enabled": body.enabled, "key_set": bool(body.key), "key_removed": body.remove_key})
    return pool.public_view(db)


class PoolOrderIn(BaseModel):
    order: list[str] = Field(min_length=1, max_length=10)


@router.put("/platform/ai-pool")
def pool_order(body: PoolOrderIn, p: Principal = Depends(require_platform("platform:administer")),
               db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    set_session_tenant(db, None, bypass_rls=True)
    pool.set_order(db, body.order)
    orr._sync_pool_rows(db)
    p.audit(db, "ai_pool.order", resource_type="platform", details={"order": body.order})
    return pool.public_view(db)


class KeyIn(BaseModel):
    key: str = Field(min_length=20, max_length=300)
    label: str | None = Field(default=None, max_length=80)


@router.post("/platform/openrouter/keys", status_code=201)
def pilot_add_key(body: KeyIn, p: Principal = Depends(require_platform("platform:administer")),
                  db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    set_session_tenant(db, None, bypass_rls=True)
    if not body.key.strip().startswith("sk-or-"):
        raise ValidationFailed("Une clé OpenRouter commence par « sk-or- » (page Keys de votre compte OpenRouter).")
    out = orr.add_key(db, body.key, body.label)
    orr.check_keys(db)
    p.audit(db, "openrouter.key_add", resource_type="platform", details={"hint": out["hint"], "label": out["label"]})
    return out


class KeyUpdateIn(BaseModel):
    key: str | None = Field(default=None, min_length=20, max_length=300)
    label: str | None = Field(default=None, max_length=80)


@router.put("/platform/openrouter/keys/{key_id}")
def pilot_update_key(key_id: str, body: KeyUpdateIn, p: Principal = Depends(require_platform("platform:administer")),
                     db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    """Update a key in place (new value after a rotation, or a new label): same place in the rotation."""
    set_session_tenant(db, None, bypass_rls=True)
    if body.key is not None and not body.key.strip().startswith("sk-or-"):
        raise ValidationFailed("Une clé OpenRouter commence par « sk-or- » (page Keys de votre compte OpenRouter).")
    out = orr.update_key(db, key_id, body.key, body.label)
    if out is None:
        raise NotFound("Clé introuvable")
    if body.key:
        orr.check_keys(db)
    p.audit(db, "openrouter.key_update", resource_type="platform",
            details={"id": key_id, "hint": out["hint"], "value_changed": bool(body.key), "label": out["label"]})
    return out


@router.delete("/platform/openrouter/keys/{key_id}", status_code=204)
def pilot_remove_key(key_id: str, p: Principal = Depends(require_platform("platform:administer")),
                     db: Session = Depends(get_db, scope="function")) -> None:
    set_session_tenant(db, None, bypass_rls=True)
    if not orr.remove_key(db, key_id):
        raise NotFound("Clé introuvable")
    p.audit(db, "openrouter.key_remove", resource_type="platform", details={"id": key_id})


@router.post("/platform/openrouter/refresh")
def pilot_refresh(p: Principal = Depends(require_platform("platform:administer")),
                  db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    set_session_tenant(db, None, bypass_rls=True)
    orr.refresh(db, force=True)
    return {**orr.public_config(db), "usage": orr.usage_summary(db), **_router_view(db)}


# ------------------------------------------------------------------ organisation
def _tenant_view(db: Session, p: Principal) -> dict[str, Any]:
    cfg = orr.config(db)
    st = orr.state(db)
    own = ai_service.own_provider(db, p.tenant_id)
    tcfg = orr.tenant_config(db, p.tenant_id)
    in_use = orr.platform_available(db) and tcfg["use_platform"] and (own is None or cfg["mode"] == "everywhere")
    return {
        "available": orr.platform_available(db), "in_use": in_use, "free_providers": [
            {"code": c, "label": pool.PROVIDERS[c]["label"]} for c in pool.usable(db)], "platform_mode": cfg["mode"],
        "own_provider": own.name if own else None, "paid_model": cfg.get("paid_model"),
        "paid_models": [{"id": m["id"], "label": m["label"], "roles": m["roles"]} for m in cfg["paid_models"] if m["enabled"]],
        "pilot_interactive_tier": cfg["interactive_tier"], "settings": tcfg,
        "free_models": [{k: m[k] for k in ("id", "name", "context_length", "json")} for m in st.get("free_models") or []][:25],
        "active_free": orr.free_models(db, p.tenant_id), "models_checked_at": st.get("models_checked_at"),
        "paid_budget": orr.paid_budget(db, p.tenant_id), "paid_used_today": orr.paid_tokens_today(db, p.tenant_id),
        "pilot_paid_cap": cfg["paid_daily_tokens_per_tenant"], "usage": orr.usage_summary(db, p.tenant_id),
    }


@router.get("/ai/openrouter")
def tenant_get(p: Principal = Depends(require("prompt:read")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    return _tenant_view(db, p)


class TenantIn(BaseModel):
    use_platform: bool | None = None
    interactive_tier: Literal["free", "paid"] | None = None
    preferred_free: list[str] | None = Field(default=None, max_length=5)
    paid_daily_tokens: int | None = Field(default=None, ge=0, le=100_000_000)


@router.put("/ai/openrouter")
def tenant_put(body: TenantIn, p: Principal = Depends(require("tenant_settings:administer")),
               db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    patch = body.model_dump(exclude_unset=True)
    orr.save_tenant_config(db, p.tenant_id, patch)
    if orr.available(db):
        orr.ensure_managed(db, p.tenant_id)
    p.audit(db, "openrouter.tenant_configure", resource_type="tenant", resource_id=p.tenant_id, details=patch)
    return _tenant_view(db, p)
