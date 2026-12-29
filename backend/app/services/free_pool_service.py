"""Free AI providers of the platform, behind (or instead of) OpenRouter.

Each provider below has a permanent free tier without a bank card and an OpenAI-compatible endpoint; the
Pilot creates a free key on the provider's site and enters it here (encrypted, never returned). The scheduler
(every 15 min by default, with the OpenRouter scan) checks each key, lists the provider's models and keeps the
best available ones; the router then uses them in order, skipping a model or provider that is failing.

Without any key nothing is faked: the organisations simply have no platform AI.
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session, object_session

from app.ai.providers import ProviderConfig
from app.core.logging import get_logger
from app.models import AIProvider, SystemSetting, TenantSetting
from app.models.ai import ProviderKind
from app.security.secrets import decrypt, encrypt
from app.services import ai_router

log = get_logger(__name__)

CONFIG_KEY = "ai.free_pool"
STATE_KEY = "ai.free_pool.state"
MANAGED_KEY = "ai.free_pool.managed"
NAME_PREFIX = "Plateforme · "

PROVIDERS: dict[str, dict[str, Any]] = {
    "groq": {"context": 12000, "label": "Groq", "base_url": "https://api.groq.com/openai/v1", "signup": "https://console.groq.com/keys",
             "preferred": ["llama-3.3-70b-versatile", "openai/gpt-oss-120b", "qwen/qwen3-32b", "openai/gpt-oss-20b", "llama-3.1-8b-instant"],
             "note": "Très rapide. Gratuit sans carte : environ 30 requêtes par minute et 1 000 par jour sur les grands modèles."},
    "gemini": {"context": 250000, "label": "Google Gemini", "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
               "signup": "https://aistudio.google.com/apikey",
               "preferred": ["gemini-3.5-flash", "gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-flash-latest"],
               "note": "Très grande fenêtre de contexte (longs documents). Gratuit sans carte via Google AI Studio."},
    "cerebras": {"context": 8000, "label": "Cerebras", "base_url": "https://api.cerebras.ai/v1", "signup": "https://cloud.cerebras.ai",
                 "preferred": ["gpt-oss-120b", "llama-3.3-70b", "qwen-3-32b", "llama3.1-8b"],
                 "note": "Très haut débit, environ 1 million de tokens par jour gratuits ; contexte réduit sur l'offre gratuite."},
    "mistral": {"context": 32000, "label": "Mistral AI", "base_url": "https://api.mistral.ai/v1", "signup": "https://console.mistral.ai/api-keys",
                "preferred": ["mistral-small-latest", "mistral-medium-latest", "open-mistral-nemo", "ministral-8b-latest"],
                "note": "Société française, hébergement européen. Offre gratuite sans carte (numéro de téléphone demandé)."},
    "github": {"context": 8000, "label": "GitHub Models", "base_url": "https://models.github.ai/inference",
               "models_url": "https://models.github.ai/catalog/models", "signup": "https://github.com/settings/personal-access-tokens",
               "preferred": ["openai/gpt-4.1-mini", "openai/gpt-4o-mini", "meta/llama-3.3-70b-instruct", "mistral-ai/mistral-small-2503"],
               "note": "Avec un compte GitHub gratuit : jeton personnel avec la permission « Models » (lecture)."},
}
DEFAULT_ORDER = ["groq", "gemini", "cerebras", "mistral", "github"]


# ------------------------------------------------------------------ settings
def _sys(db: Session, key: str) -> Any:
    return db.scalar(select(SystemSetting.value).where(SystemSetting.key == key))


def _sys_save(db: Session, key: str, value: Any) -> None:
    row = db.scalar(select(SystemSetting).where(SystemSetting.key == key))
    if row is None:
        db.add(SystemSetting(key=key, value=value))
    else:
        row.value = value
    db.flush()


def config(db: Session) -> dict[str, Any]:
    raw = _sys(db, CONFIG_KEY)
    raw = raw if isinstance(raw, dict) else {}
    providers = {code: {"enabled": True, "enc": None, "hint": None, **(raw.get("providers") or {}).get(code, {})} for code in PROVIDERS}
    order = [c for c in raw.get("order") or [] if c in PROVIDERS]
    order += [c for c in DEFAULT_ORDER if c not in order]
    return {"providers": providers, "order": order}


def state(db: Session) -> dict[str, Any]:
    raw = _sys(db, STATE_KEY)
    return dict(raw) if isinstance(raw, dict) else {}


def set_provider(db: Session, code: str, *, enabled: bool | None = None, key: str | None = None, remove_key: bool = False) -> None:
    cfg = config(db)
    entry = cfg["providers"][code]
    if enabled is not None:
        entry["enabled"] = enabled
    if key:
        entry["enc"], entry["hint"] = encrypt(key.strip()), f"…{key.strip()[-4:]}"
    if remove_key:
        entry["enc"], entry["hint"] = None, None
    _sys_save(db, CONFIG_KEY, cfg)


def set_order(db: Session, order: list[str]) -> None:
    cfg = config(db)
    cfg["order"] = [c for c in order if c in PROVIDERS] + [c for c in DEFAULT_ORDER if c not in order]
    _sys_save(db, CONFIG_KEY, cfg)


def _secret(cfg: dict[str, Any], code: str) -> str | None:
    enc = cfg["providers"][code].get("enc")
    return decrypt(enc) if enc else None


def usable(db: Session) -> list[str]:
    """Providers with a key, enabled, whose last check found at least one model — in the Pilot's order."""
    cfg = config(db)
    st = state(db).get("providers") or {}
    return [c for c in cfg["order"] if cfg["providers"][c]["enabled"] and cfg["providers"][c].get("enc")
            and (st.get(c) or {}).get("models_chosen")]


def available(db: Session) -> bool:
    return bool(usable(db))


# ------------------------------------------------------------------ scheduled check
def _client() -> httpx.Client:
    from app.ai import providers

    return httpx.Client(timeout=20, transport=providers.transport)


def _model_ids(code: str, data: Any) -> list[str]:
    rows = data.get("data") if isinstance(data, dict) else data
    ids = []
    for m in rows or []:
        mid = str((m or {}).get("id") or (m or {}).get("name") or "")
        if mid.startswith("models/"):
            mid = mid[len("models/"):]
        if mid and not any(x in mid.lower() for x in ("embed", "whisper", "tts", "image", "vision-only", "guard", "moderation", "audio")):
            ids.append(mid)
    return ids


def _choose(code: str, ids: list[str]) -> list[str]:
    preferred = PROVIDERS[code]["preferred"]
    lower = {i.lower(): i for i in ids}
    chosen = [lower[p.lower()] for p in preferred if p.lower() in lower]
    if len(chosen) < 3:  # preferred names changed: keep chat models that look capable
        for i in ids:
            if i not in chosen and any(k in i.lower() for k in ("70b", "120b", "flash", "small", "medium", "mini", "32b", "large")):
                chosen.append(i)
            if len(chosen) >= 4:
                break
    return chosen[:4]


def check(db: Session) -> dict[str, Any]:
    """Check each key and refresh the models of each provider (called by the scheduler and by the Pilot)."""
    cfg = config(db)
    out: dict[str, Any] = {}
    with _client() as c:
        for code, meta in PROVIDERS.items():
            entry = cfg["providers"][code]
            row: dict[str, Any] = {"checked_at": datetime.now(UTC).isoformat()}
            secret = _secret(cfg, code)
            if not secret:
                row.update(ok=None, error=None, models_chosen=[], models_count=0)
                out[code] = row
                continue
            url = meta.get("models_url") or f"{meta['base_url']}/models"
            try:
                r = c.get(url, headers={"Authorization": f"Bearer {secret}"})
                if r.status_code >= 400:
                    row.update(ok=False, error=f"HTTP {r.status_code}", models_chosen=[], models_count=0)
                else:
                    ids = _model_ids(code, r.json())
                    row.update(ok=True, error=None, models_count=len(ids), models_chosen=_choose(code, ids))
            except (httpx.HTTPError, ValueError) as exc:
                row.update(ok=False, error=str(exc)[:200], models_chosen=[], models_count=0)
            row["enabled"] = entry["enabled"]
            out[code] = row
    st = {"providers": out, "checked_at": datetime.now(UTC).isoformat()}
    _sys_save(db, STATE_KEY, st)
    return st


def public_view(db: Session) -> dict[str, Any]:
    cfg = config(db)
    st = state(db)
    rows = []
    for code in cfg["order"]:
        meta, entry, s = PROVIDERS[code], cfg["providers"][code], (st.get("providers") or {}).get(code) or {}
        rows.append({"code": code, "label": meta["label"], "signup": meta["signup"], "note": meta["note"], "base_url": meta["base_url"],
                     "enabled": entry["enabled"], "has_key": bool(entry.get("enc")), "hint": entry.get("hint"),
                     "ok": s.get("ok"), "error": s.get("error"), "models": s.get("models_chosen") or [],
                     "models_count": s.get("models_count") or 0, "checked_at": s.get("checked_at")})
    return {"providers": rows, "checked_at": st.get("checked_at"), "usable": usable(db)}


# ------------------------------------------------------------------ per-organisation provider rows
def is_managed(p: AIProvider) -> bool:
    return p.api_key_encrypted is None and p.name.startswith(NAME_PREFIX) and \
        any(p.base_url == meta["base_url"] for meta in PROVIDERS.values())


def context_for(db: Session, model: str) -> int | None:
    """Usable window of a free-provider model (free tiers cap requests well below the model's headline size)."""
    for code, row in (state(db).get("providers") or {}).items():
        if model in (row.get("models_chosen") or []) and code in PROVIDERS:
            return int(PROVIDERS[code]["context"])
    return None


def code_of(p: AIProvider) -> str | None:
    return next((c for c, meta in PROVIDERS.items() if meta["base_url"] == p.base_url), None)


def _managed_ids(db: Session, tenant_id: uuid.UUID) -> dict[str, str]:
    raw = db.scalar(select(TenantSetting.value).where(TenantSetting.tenant_id == tenant_id, TenantSetting.key == MANAGED_KEY))
    return dict(raw) if isinstance(raw, dict) else {}


def ensure(db: Session, tenant_id: uuid.UUID) -> list[AIProvider]:
    """This organisation's rows for the usable free providers, in order (others deactivated)."""
    ids = _managed_ids(db, tenant_id)
    wanted = usable(db)
    st = (state(db).get("providers") or {})
    out: list[AIProvider] = []
    for code in PROVIDERS:
        p = db.get(AIProvider, uuid.UUID(ids[code])) if ids.get(code) else None
        if code not in wanted:
            if p is not None and p.is_active:
                p.is_active = False
            continue
        model = (st.get(code) or {}).get("models_chosen", [None])[0]
        if p is None or p.tenant_id != tenant_id:
            p = AIProvider(tenant_id=tenant_id, name=f"{NAME_PREFIX}{PROVIDERS[code]['label']} (gratuit)", kind=ProviderKind.openai_compatible,
                           base_url=PROVIDERS[code]["base_url"], default_model=model, max_tokens=1500, timeout_seconds=60,
                           is_active=True, is_default=False, temperature=0.1, api_key_hint="plateforme")
            db.add(p)
            db.flush()
            ids[code] = str(p.id)
        if (p.default_model, p.is_active) != (model, True):
            p.default_model, p.is_active = model, True
    if ids != _managed_ids(db, tenant_id):
        row = db.scalar(select(TenantSetting).where(TenantSetting.tenant_id == tenant_id, TenantSetting.key == MANAGED_KEY))
        if row is None:
            db.add(TenantSetting(tenant_id=tenant_id, key=MANAGED_KEY, value=ids))
        else:
            row.value = ids
        db.flush()
    by_code = {c: db.get(AIProvider, uuid.UUID(ids[c])) for c in wanted if ids.get(c)}
    healthy = [by_code[c] for c in wanted if by_code.get(c) and not _all_cooling(db, c)]
    cooling = [by_code[c] for c in wanted if by_code.get(c) and _all_cooling(db, c)]
    out = [p for p in healthy + cooling if p is not None]
    return out


def _all_cooling(db: Session, code: str) -> bool:
    models = ((state(db).get("providers") or {}).get(code) or {}).get("models_chosen") or []
    return bool(models) and all(ai_router.cooling(m) for m in models)


def build_config(p: AIProvider, model: str | None, *, feature: str | None = None, need_tokens: int = 0) -> ProviderConfig:
    """Platform key, best healthy model of this provider, answer capped per feature."""
    from app.services import openrouter_service as orr

    db = object_session(p)
    assert db is not None
    code = code_of(p) or ""
    cfg = config(db)
    secret = _secret(cfg, code)
    models = ((state(db).get("providers") or {}).get(code) or {}).get("models_chosen") or [p.default_model]
    ordered = [m for m in models if m and not ai_router.cooling(m)] + [m for m in models if m and ai_router.cooling(m)]
    if model and model in ordered and not ai_router.cooling(model):
        ordered = [model, *[m for m in ordered if m != model]]
    ocfg = orr.config(db)
    caps = (ocfg.get("optimize") or {}).get("feature_caps") or {}
    max_out = ai_router.output_cap(feature, ocfg["max_output_tokens"]["free"], caps)
    return ProviderConfig(kind="openai_compatible", api_key=secret, model=ordered[0] if ordered else (p.default_model or ""),
                          base_url=PROVIDERS[code]["base_url"] if code else p.base_url, temperature=p.temperature,
                          max_tokens=max_out, timeout_seconds=p.timeout_seconds)
