"""OpenRouter as the platform's default AI gateway.

* Every organisation always has an AI provider: when it has none of its own (or when the Pilot chooses
  « everywhere »), requests go through OpenRouter with the platform keys.
* Two tiers: **free** models (`:free`, plus the `openrouter/free` router as last resort) for document processing
  (classification, extraction, splitting, summaries…), **paid** model for interactive work (Lina, Victor,
  agents) when the Pilot has entered a paid model — with automatic fallback to the free tier.
* Automatic fallback inside OpenRouter (`models` list) and across keys (refused / out of credit / rate-limited).
* A scan of the free models runs every `scan_interval_minutes` (30 by default) and keeps the best ones;
  keys are checked every `key_check_hours` (24) and when someone signs in if the last check is older.
* Token management: output caps per tier, prompts trimmed to fit the model's context window, daily paid-token
  budget per organisation (the free tier takes over once it is spent).

Keys: the environment (`DOCUMIND_OPENROUTER_API_KEYS`) and the Pilot screen. Encrypted, never returned.
"""
from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session, object_session

from app.ai.providers import ProviderConfig
from app.core.config import get_settings
from app.models import AIProvider, SystemSetting, TenantSetting
from app.models.ai import AIUsageEvent, ProviderKind
from app.security.secrets import decrypt, encrypt

log = logging.getLogger(__name__)

BASE_URL = "https://openrouter.ai/api/v1"
FREE_ROUTER = "openrouter/free"
CONFIG_KEY = "openrouter.config"
STATE_KEY = "openrouter.state"
TENANT_KEY = "openrouter.tenant"
MANAGED_KEY = "openrouter.managed"
NAME_FREE = "OpenRouter · modèles gratuits"
NAME_PAID = "OpenRouter · modèle payant"

PROCESSING_FEATURES = {"classification", "metadata_extraction", "document_splitting", "document_summary",
                       "connection_test", "prompt_test", "translation"}
# well-known reliable free families get a bonus when ranking (the list is only a preference: the scan decides)
PREFERRED = ("meta-llama/llama-3.3-70b", "deepseek/deepseek-chat", "deepseek/deepseek-r1", "google/gemini",
             "qwen/qwen3", "qwen/qwen-2.5-72b", "mistralai/mistral-small", "openai/gpt-oss", "nvidia/")

DEFAULTS: dict[str, Any] = {
    "enabled": True,
    "mode": "default",              # default: organisations without their own provider · everywhere: all of them
    "keys": [],                     # [{id, label, enc, hint, added_at}]
    "free_mode": "auto",            # auto (scan) | manual (pinned list)
    "free_pinned": [],
    "max_fallbacks": 3,             # models per request (OpenRouter tries them in order)
    "paid_model": None,             # e.g. anthropic/claude-sonnet-4.5 — used for interactive features
    "paid_fallbacks": [],
    "interactive_tier": "paid",     # paid | free (paid only applies when a paid model is set)
    "scan_interval_minutes": 30,
    "key_check_hours": 24,
    "max_output_tokens": {"free": 1500, "paid": 2048},
    "context_ratio": 0.75,          # share of the context window the prompt may use
    "paid_daily_tokens_per_tenant": 200_000,
}
TENANT_DEFAULTS: dict[str, Any] = {
    "use_platform": True,           # the organisation may opt out (it then needs its own provider)
    "interactive_tier": None,       # None = the Pilot's choice; "free" forces free for interactive work too
    "preferred_free": [],           # models picked among the scanned free models, tried first
    "paid_daily_tokens": None,      # lower than the Pilot's cap, never higher
}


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


def _tenant_value(db: Session, tenant_id: uuid.UUID, key: str) -> Any:
    return db.scalar(select(TenantSetting.value).where(TenantSetting.tenant_id == tenant_id, TenantSetting.key == key))


def _tenant_save(db: Session, tenant_id: uuid.UUID, key: str, value: Any) -> None:
    row = db.scalar(select(TenantSetting).where(TenantSetting.tenant_id == tenant_id, TenantSetting.key == key))
    if row is None:
        db.add(TenantSetting(tenant_id=tenant_id, key=key, value=value))
    else:
        row.value = value
    db.flush()


def config(db: Session) -> dict[str, Any]:
    cfg = dict(DEFAULTS)
    raw = _sys(db, CONFIG_KEY)
    if isinstance(raw, dict):
        cfg.update({k: v for k, v in raw.items() if k in DEFAULTS})
    cfg["max_output_tokens"] = {**DEFAULTS["max_output_tokens"], **(cfg.get("max_output_tokens") or {})}
    return cfg


def env_keys() -> list[str]:
    return [k.strip() for k in (get_settings().openrouter_api_keys or "").split(",") if k.strip()]


def all_keys(cfg: dict[str, Any]) -> list[dict[str, Any]]:
    """Usable keys in order: Pilot keys first (newest choice of the Pilot), then the environment's."""
    out = [{"id": k["id"], "label": k.get("label") or "", "hint": k.get("hint"), "source": "pilot", "secret": decrypt(k["enc"])}
           for k in cfg.get("keys") or [] if k.get("enc")]
    out += [{"id": f"env-{i}", "label": "Variable d'environnement", "hint": f"…{k[-4:]}", "source": "env", "secret": k}
            for i, k in enumerate(env_keys())]
    return out


def state(db: Session) -> dict[str, Any]:
    raw = _sys(db, STATE_KEY)
    return dict(raw) if isinstance(raw, dict) else {}


def public_config(db: Session) -> dict[str, Any]:
    cfg = config(db)
    st = state(db)
    key_status = {k.get("id"): k for k in st.get("keys") or []}
    keys = [{"id": k["id"], "label": k["label"], "hint": k["hint"], "source": k["source"], "status": key_status.get(k["id"])}
            for k in all_keys(cfg)]
    return {**{k: v for k, v in cfg.items() if k != "keys"}, "keys": keys, "state": {k: v for k, v in st.items() if k != "keys"}}


def save_config(db: Session, patch: dict[str, Any]) -> dict[str, Any]:
    cfg = config(db)
    for k, v in patch.items():
        if k in DEFAULTS and k != "keys":
            cfg[k] = v
    cfg["max_fallbacks"] = max(1, min(int(cfg["max_fallbacks"]), 5))
    cfg["scan_interval_minutes"] = max(5, min(int(cfg["scan_interval_minutes"]), 24 * 60))
    cfg["key_check_hours"] = max(1, min(int(cfg["key_check_hours"]), 24 * 7))
    _sys_save(db, CONFIG_KEY, cfg)
    return cfg


def add_key(db: Session, secret: str, label: str | None) -> dict[str, Any]:
    cfg = config(db)
    entry = {"id": uuid.uuid4().hex[:12], "label": (label or "").strip()[:80], "enc": encrypt(secret.strip()),
             "hint": f"…{secret.strip()[-4:]}", "added_at": datetime.now(UTC).isoformat()}
    cfg["keys"] = [entry, *(cfg.get("keys") or [])]
    _sys_save(db, CONFIG_KEY, cfg)
    return {"id": entry["id"], "hint": entry["hint"], "label": entry["label"]}


def remove_key(db: Session, key_id: str) -> bool:
    cfg = config(db)
    before = len(cfg.get("keys") or [])
    cfg["keys"] = [k for k in cfg.get("keys") or [] if k["id"] != key_id]
    _sys_save(db, CONFIG_KEY, cfg)
    return len(cfg["keys"]) < before


def tenant_config(db: Session, tenant_id: uuid.UUID) -> dict[str, Any]:
    cfg = dict(TENANT_DEFAULTS)
    raw = _tenant_value(db, tenant_id, TENANT_KEY)
    if isinstance(raw, dict):
        cfg.update({k: v for k, v in raw.items() if k in TENANT_DEFAULTS})
    return cfg


def save_tenant_config(db: Session, tenant_id: uuid.UUID, patch: dict[str, Any]) -> dict[str, Any]:
    cfg = tenant_config(db, tenant_id)
    for k, v in patch.items():
        if k in TENANT_DEFAULTS:
            cfg[k] = v
    if cfg.get("interactive_tier") not in (None, "free", "paid"):
        cfg["interactive_tier"] = None
    _tenant_save(db, tenant_id, TENANT_KEY, cfg)
    return cfg


# ------------------------------------------------------------------ scan & checks
def _client() -> httpx.Client:
    from app.ai import providers

    return httpx.Client(timeout=20, transport=providers.transport)


def _is_free(m: dict[str, Any]) -> bool:
    pricing = m.get("pricing") or {}
    try:
        zero = float(pricing.get("prompt", "1")) == 0 and float(pricing.get("completion", "1")) == 0
    except (TypeError, ValueError):
        zero = False
    return str(m.get("id", "")).endswith(":free") or zero


def _text_model(m: dict[str, Any]) -> bool:
    arch = m.get("architecture") or {}
    outs = arch.get("output_modalities") or ["text"]
    ins = arch.get("input_modalities") or ["text"]
    return "text" in outs and "text" in ins


def _score(m: dict[str, Any]) -> float:
    mid = str(m.get("id", ""))
    params = set(m.get("supported_parameters") or [])
    s = min(int(m.get("context_length") or 0), 200_000) / 10_000
    if "response_format" in params or "structured_outputs" in params:
        s += 6
    if any(mid.startswith(p) for p in PREFERRED):
        s += 8
    if "vision" in mid or "embed" in mid:
        s -= 10
    return round(s, 2)


def scan_models(db: Session) -> dict[str, Any]:
    """List OpenRouter's models (public endpoint), keep the free text models, ranked."""
    st = state(db)
    try:
        with _client() as c:
            resp = c.get(f"{BASE_URL}/models")
            resp.raise_for_status()
            data = resp.json().get("data") or []
    except (httpx.HTTPError, ValueError) as exc:
        st.update({"models_checked_at": datetime.now(UTC).isoformat(), "models_error": str(exc)[:300]})
        _sys_save(db, STATE_KEY, st)
        return st
    free = [m for m in data if _is_free(m) and _text_model(m) and int(m.get("context_length") or 0) >= 8000]
    ranked = sorted(({"id": m["id"], "name": m.get("name") or m["id"], "context_length": int(m.get("context_length") or 0),
                      "json": bool({"response_format", "structured_outputs"} & set(m.get("supported_parameters") or [])),
                      "score": _score(m)} for m in free), key=lambda x: -x["score"])
    index = {m["id"]: {"context_length": int(m.get("context_length") or 0),
                       "prompt": (m.get("pricing") or {}).get("prompt"), "completion": (m.get("pricing") or {}).get("completion")}
             for m in data if not _is_free(m) and m.get("id") in _paid_ids(db)}
    previous = [m["id"] for m in st.get("free_models") or []][:5]
    st.update({"models_checked_at": datetime.now(UTC).isoformat(), "models_error": None, "free_models": ranked[:40],
               "free_count": len(free), "paid_index": index, "models_total": len(data)})
    st["changed"] = previous != [m["id"] for m in ranked[:5]]
    _sys_save(db, STATE_KEY, st)
    return st


def _paid_ids(db: Session) -> set[str]:
    cfg = config(db)
    return {x for x in [cfg.get("paid_model"), *(cfg.get("paid_fallbacks") or [])] if x}


def check_keys(db: Session) -> dict[str, Any]:
    """Ask OpenRouter about each key: valid, free tier, usage, limit, rate limit."""
    cfg = config(db)
    st = state(db)
    out: list[dict[str, Any]] = []
    with _client() as c:
        for k in all_keys(cfg):
            entry: dict[str, Any] = {"id": k["id"], "checked_at": datetime.now(UTC).isoformat()}
            try:
                r = c.get(f"{BASE_URL}/key", headers={"Authorization": f"Bearer {k['secret']}"})
                if r.status_code >= 400:
                    entry.update(ok=False, error=f"HTTP {r.status_code}")
                else:
                    d = (r.json() or {}).get("data") or {}
                    entry.update(ok=True, usage=d.get("usage"), limit=d.get("limit"), limit_remaining=d.get("limit_remaining"),
                                 is_free_tier=d.get("is_free_tier"), rate_limit=d.get("rate_limit"), label=d.get("label"))
            except httpx.HTTPError as exc:
                entry.update(ok=False, error=str(exc)[:200])
            out.append(entry)
    st.update({"keys": out, "keys_checked_at": datetime.now(UTC).isoformat()})
    _sys_save(db, STATE_KEY, st)
    return st


def _older_than(iso: str | None, delta: timedelta) -> bool:
    if not iso:
        return True
    try:
        return datetime.fromisoformat(iso) <= datetime.now(UTC) - delta
    except ValueError:
        return True


def refresh(db: Session, *, force: bool = False) -> dict[str, Any]:
    cfg = config(db)
    st = state(db)
    did: dict[str, Any] = {"models": False, "keys": False}
    if not cfg["enabled"]:
        return did
    if force or _older_than(st.get("models_checked_at"), timedelta(minutes=cfg["scan_interval_minutes"])):
        scan_models(db)
        did["models"] = True
    if force or _older_than(state(db).get("keys_checked_at"), timedelta(hours=cfg["key_check_hours"])):
        check_keys(db)
        did["keys"] = True
    if did["models"] or did["keys"]:
        sync_all_managed(db)
    db.commit()
    return did


def refresh_if_stale(db: Session) -> bool:
    """Called when someone signs in: queue a check if the keys were not verified for `key_check_hours`."""
    cfg = config(db)
    if not cfg["enabled"] or not all_keys(cfg):
        return False
    st = state(db)
    stale = _older_than(st.get("keys_checked_at"), timedelta(hours=cfg["key_check_hours"])) or \
        _older_than(st.get("models_checked_at"), timedelta(minutes=cfg["scan_interval_minutes"]))
    if not stale or not _older_than(st.get("refresh_requested_at"), timedelta(minutes=10)):
        return False
    st["refresh_requested_at"] = datetime.now(UTC).isoformat()
    _sys_save(db, STATE_KEY, st)
    try:
        from app.workers.celery_app import openrouter_refresh_task

        openrouter_refresh_task.delay(False)
    except Exception:  # noqa: BLE001 - signing in must never fail because the broker is down
        log.warning("openrouter_refresh_enqueue_failed")
    return True


# ------------------------------------------------------------------ model selection
def free_models(db: Session, tenant_id: uuid.UUID | None = None) -> list[str]:
    cfg = config(db)
    st = state(db)
    scanned = [m["id"] for m in st.get("free_models") or []]
    chosen = list(cfg.get("free_pinned") or []) if cfg["free_mode"] == "manual" else []
    if tenant_id is not None:
        chosen = [m for m in tenant_config(db, tenant_id).get("preferred_free") or [] if m in scanned or m in chosen] + chosen
    seen: list[str] = []
    for m in [*chosen, *scanned]:
        if m not in seen:
            seen.append(m)
    n = cfg["max_fallbacks"]
    return [*seen[: max(0, n - 1)], FREE_ROUTER] if seen else [FREE_ROUTER]


def context_length(db: Session, model: str) -> int:
    st = state(db)
    for m in st.get("free_models") or []:
        if m["id"] == model:
            return int(m["context_length"]) or 32_000
    info = (st.get("paid_index") or {}).get(model) or {}
    return int(info.get("context_length") or 32_000)


def paid_tokens_today(db: Session, tenant_id: uuid.UUID) -> int:
    ids = managed_ids(db, tenant_id)
    if not ids.get("paid"):
        return 0
    start = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    return int(db.scalar(select(func.coalesce(func.sum(AIUsageEvent.input_tokens + AIUsageEvent.output_tokens), 0)).where(
        AIUsageEvent.tenant_id == tenant_id, AIUsageEvent.provider_id == uuid.UUID(ids["paid"]),
        AIUsageEvent.created_at >= start)) or 0)


def paid_budget(db: Session, tenant_id: uuid.UUID) -> int:
    cap = int(config(db)["paid_daily_tokens_per_tenant"] or 0)
    own = tenant_config(db, tenant_id).get("paid_daily_tokens")
    return min(cap, int(own)) if own is not None else cap


# ------------------------------------------------------------------ managed providers (one free, one paid per organisation)
def managed_ids(db: Session, tenant_id: uuid.UUID) -> dict[str, str]:
    raw = _tenant_value(db, tenant_id, MANAGED_KEY)
    return dict(raw) if isinstance(raw, dict) else {}


def is_managed(p: AIProvider) -> bool:
    return p.base_url == BASE_URL and p.name in (NAME_FREE, NAME_PAID) and p.api_key_encrypted is None


def available(db: Session) -> bool:
    cfg = config(db)
    return bool(cfg["enabled"] and all_keys(cfg))


def ensure_managed(db: Session, tenant_id: uuid.UUID) -> dict[str, AIProvider]:
    """Create / update this organisation's OpenRouter providers. Returns {"free": …, "paid": …?}."""
    cfg = config(db)
    ids = dict(managed_ids(db, tenant_id))
    out: dict[str, AIProvider] = {}
    wanted = {"free": (NAME_FREE, free_models(db, tenant_id)[0], cfg["max_output_tokens"]["free"])}
    if cfg.get("paid_model"):
        wanted["paid"] = (NAME_PAID, cfg["paid_model"], cfg["max_output_tokens"]["paid"])
    for tier, (name, model, max_out) in wanted.items():
        p = db.get(AIProvider, uuid.UUID(ids[tier])) if ids.get(tier) else None
        if p is None or p.tenant_id != tenant_id:
            p = AIProvider(tenant_id=tenant_id, name=name, kind=ProviderKind.openai_compatible, base_url=BASE_URL,
                           default_model=model, max_tokens=max_out, timeout_seconds=90, is_active=True, is_default=False,
                           temperature=0.1)
            db.add(p)
            db.flush()
            ids[tier] = str(p.id)
        if (p.default_model, p.max_tokens, p.is_active) != (model, max_out, True):
            p.default_model, p.max_tokens, p.is_active = model, max_out, True
        if p.api_key_hint != "plateforme":
            p.api_key_hint = "plateforme"
        out[tier] = p
    if "paid" not in wanted and ids.get("paid"):
        old = db.get(AIProvider, uuid.UUID(ids["paid"]))
        if old is not None:
            old.is_active = False
    if ids != managed_ids(db, tenant_id):
        _tenant_save(db, tenant_id, MANAGED_KEY, ids)
    return out


def sync_all_managed(db: Session) -> int:
    """After a scan: refresh the default model of every organisation's managed providers."""
    from app.database.session import session_scope

    db.commit()  # the new settings must be visible to the per-organisation sessions below
    tenants = [t for (t,) in db.execute(select(TenantSetting.tenant_id).where(TenantSetting.key == MANAGED_KEY))]
    for tid in tenants:
        with session_scope(tenant_id=tid) as tdb:
            ensure_managed(tdb, tid)
    return len(tenants)


def pick(db: Session, tenant_id: uuid.UUID, feature: str | None, own: AIProvider | None) -> AIProvider | None:
    """The provider to use for this request. `own` is the organisation's own default provider (or None)."""
    if not available(db):
        return own
    tcfg = tenant_config(db, tenant_id)
    if not tcfg["use_platform"]:
        return own
    cfg = config(db)
    if own is not None and cfg["mode"] != "everywhere":
        return own
    managed = ensure_managed(db, tenant_id)
    interactive = feature is not None and feature not in PROCESSING_FEATURES and not feature.startswith("embedding")
    tier = (tcfg.get("interactive_tier") or cfg["interactive_tier"]) if interactive else "free"
    if tier == "paid" and "paid" in managed and paid_tokens_today(db, tenant_id) < paid_budget(db, tenant_id):
        return managed["paid"]
    return managed["free"]


def fallback_for(db: Session, tenant_id: uuid.UUID, primary: AIProvider) -> AIProvider | None:
    """Automatic fallback: the free OpenRouter tier behind any other provider."""
    if not available(db) or not tenant_config(db, tenant_id)["use_platform"]:
        return None
    managed = ensure_managed(db, tenant_id)
    free = managed["free"]
    return None if free.id == primary.id else free


def build_config(p: AIProvider, model: str | None) -> ProviderConfig:
    """Request settings for a managed provider: platform keys, model + fallbacks, token caps."""
    db = object_session(p)
    assert db is not None
    cfg = config(db)
    keys = [k["secret"] for k in all_keys(cfg)]
    if p.name == NAME_PAID:
        chain = [model or cfg["paid_model"], *(cfg.get("paid_fallbacks") or [])]
        chain += free_models(db, p.tenant_id)[:1]  # a free model as the last resort
        max_out = cfg["max_output_tokens"]["paid"]
        extra: dict[str, Any] = {}
    else:
        free = free_models(db, p.tenant_id)
        chain = [model, *free] if model and model not in free else free
        max_out = cfg["max_output_tokens"]["free"]
        extra = {"response_format": None}  # many free models reject it; answers are parsed leniently
    seen: list[str] = []
    for m in chain:
        if m and m not in seen:
            seen.append(m)
    seen = seen[: max(cfg["max_fallbacks"], 2)]
    extra["models"] = seen
    extra["usage"] = {"include": True}
    settings = get_settings()
    return ProviderConfig(kind="openai_compatible", api_key=keys[0] if keys else None, model=seen[0], base_url=BASE_URL,
                          temperature=p.temperature, max_tokens=max_out, timeout_seconds=p.timeout_seconds,
                          extra_body=extra, extra_headers={"HTTP-Referer": settings.openrouter_site_url, "X-Title": "Doctasens AI"},
                          alt_keys=tuple(keys[1:]))


# ------------------------------------------------------------------ token management
def prompt_budget_chars(db: Session, cfg: ProviderConfig) -> int:
    ratio = float(config(db)["context_ratio"])
    ctx = context_length(db, cfg.model)
    tokens = max(2_000, int(ctx * ratio) - cfg.max_tokens)
    return int(tokens * 3.5)  # ≈ characters per token for French / English text


def fit(system: str, user: str, budget_chars: int) -> tuple[str, str, bool]:
    """Trim the middle of the user message so that system + user fit the budget (instructions at the start and
    the question at the end are kept)."""
    total = len(system) + len(user)
    if total <= budget_chars:
        return system, user, False
    keep = max(1_000, budget_chars - len(system))
    head, tail = int(keep * 0.7), int(keep * 0.3)
    return system, user[:head] + "\n\n[… contenu tronqué pour tenir dans la fenêtre du modèle …]\n\n" + user[-tail:], True


def usage_summary(db: Session, tenant_id: uuid.UUID | None = None, days: int = 30) -> dict[str, Any]:
    since = datetime.now(UTC) - timedelta(days=days)
    q = select(AIUsageEvent.tenant_id, AIUsageEvent.provider_id, AIUsageEvent.status,
               func.count(), func.coalesce(func.sum(AIUsageEvent.input_tokens), 0), func.coalesce(func.sum(AIUsageEvent.output_tokens), 0)
               ).where(AIUsageEvent.created_at >= since, AIUsageEvent.provider_kind == ProviderKind.openai_compatible.value)
    if tenant_id is not None:
        q = q.where(AIUsageEvent.tenant_id == tenant_id)
    q = q.group_by(AIUsageEvent.tenant_id, AIUsageEvent.provider_id, AIUsageEvent.status)
    tiers = {"free": {"requests": 0, "errors": 0, "tokens": 0}, "paid": {"requests": 0, "errors": 0, "tokens": 0}}
    managed_cache: dict[uuid.UUID, dict[str, str]] = {}
    for tid, pid, status, n, tin, tout in db.execute(q):
        ids = managed_cache.setdefault(tid, managed_ids(db, tid))
        tier = "paid" if pid and str(pid) == ids.get("paid") else "free" if pid and str(pid) == ids.get("free") else None
        if tier is None:
            continue
        tiers[tier]["requests"] += n
        tiers[tier]["tokens"] += int(tin) + int(tout)
        if status != "success":
            tiers[tier]["errors"] += n
    return {"days": days, "tiers": tiers}
