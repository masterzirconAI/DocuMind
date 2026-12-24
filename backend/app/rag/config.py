"""RAG engine configuration (Pilot): activation, provider registry, embeddings, retrieval — plus tenant overrides.

Stored in ``system_settings`` (``rag.settings``, ``rag.providers``) and ``tenant_settings`` (``rag.tenant``).
When the engine is disabled (default), :func:`effective` returns ``None`` and every existing code path (Lina with
the organisation's own AI providers, hybrid search) behaves exactly as before.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.providers import ProviderConfig
from app.core.errors import ValidationFailed
from app.models import SystemSetting, TenantSetting
from app.security import secrets as secret_box

SETTINGS_KEY, PROVIDERS_KEY, TENANT_KEY = "rag.settings", "rag.providers", "rag.tenant"

# Provider kinds: name, whether a key is needed, embeddings support, and default endpoint.
KINDS: dict[str, dict[str, Any]] = {
    "openai": {"name": "OpenAI", "needs_key": True, "embeddings": True, "base_url": "https://api.openai.com/v1",
               "chat_example": "gpt-4.1-mini", "embedding_example": "text-embedding-3-small"},
    "anthropic": {"name": "Anthropic Claude", "needs_key": True, "embeddings": False, "base_url": "https://api.anthropic.com",
                  "chat_example": "claude-sonnet-4-5", "embedding_example": None},
    "azure_openai": {"name": "Azure OpenAI", "needs_key": True, "embeddings": True, "base_url": None,
                     "chat_example": "nom-du-déploiement", "embedding_example": "nom-du-déploiement-embeddings"},
    "gemini": {"name": "Google Gemini", "needs_key": True, "embeddings": True, "base_url": "https://generativelanguage.googleapis.com/v1beta",
               "chat_example": "gemini-2.5-flash", "embedding_example": "text-embedding-004"},
    "ollama": {"name": "Ollama (auto-hébergé)", "needs_key": False, "embeddings": True, "base_url": "http://localhost:11434/v1",
               "chat_example": "llama3.1", "embedding_example": "nomic-embed-text"},
    "openai_compatible": {"name": "Compatible OpenAI", "needs_key": False, "embeddings": True, "base_url": None,
                          "chat_example": "mistral-large-latest", "embedding_example": "mistral-embed"},
}

DEFAULT_RETRIEVAL: dict[str, Any] = {"chunk_size": 1200, "chunk_overlap": 150, "top_k": 8, "min_similarity": 0.25, "hybrid": True,
                                     "rerank": False, "max_context_chars": 30000, "include_metadata": True, "citations": True}
DEFAULT_EMBEDDING: dict[str, Any] = {"provider_id": None, "model": None, "dimensions": None, "batch_size": 32,
                                     "max_input_chars": 8000, "strategy": "on_ingest"}
TENANT_OVERRIDABLE = ("top_k", "min_similarity", "citations", "include_metadata")


def default_settings() -> dict[str, Any]:
    return {"enabled": False, "llm_provider_id": None, "llm_model": None, "fallback_provider_id": None, "fallback_model": None,
            "temperature": 0.1, "max_tokens": 1200, "embedding": dict(DEFAULT_EMBEDDING), "retrieval": dict(DEFAULT_RETRIEVAL),
            "embedding_version": 1, "version": 1}


def _row(db: Session, key: str) -> SystemSetting | None:
    return db.scalar(select(SystemSetting).where(SystemSetting.key == key))


def get_settings(db: Session) -> dict[str, Any]:
    row = _row(db, SETTINGS_KEY)
    cfg = default_settings()
    if row and isinstance(row.value, dict):
        v = row.value
        cfg.update({k: v[k] for k in cfg if k in v and k not in ("embedding", "retrieval")})
        cfg["embedding"].update(v.get("embedding") or {})
        cfg["retrieval"].update(v.get("retrieval") or {})
    return cfg


def save_settings(db: Session, cfg: dict[str, Any]) -> None:
    row = _row(db, SETTINGS_KEY)
    if row is None:
        db.add(SystemSetting(key=SETTINGS_KEY, value=cfg))
    else:
        row.value = cfg


def get_providers(db: Session) -> list[dict[str, Any]]:
    row = _row(db, PROVIDERS_KEY)
    return list(row.value) if row and isinstance(row.value, list) else []


def save_providers(db: Session, providers: list[dict[str, Any]]) -> None:
    row = _row(db, PROVIDERS_KEY)
    if row is None:
        db.add(SystemSetting(key=PROVIDERS_KEY, value=providers))
    else:
        row.value = providers


def public_provider(p: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in p.items() if k != "secret_encrypted"} | {"has_secret": bool(p.get("secret_encrypted")),
                                                                    "kind_name": KINDS.get(p.get("kind", ""), {}).get("name")}


def find_provider(db: Session, provider_id: str | None) -> dict[str, Any] | None:
    return next((p for p in get_providers(db) if p.get("id") == provider_id), None) if provider_id else None


def provider_config(p: dict[str, Any], model: str, *, temperature: float | None = None, max_tokens: int = 1200) -> ProviderConfig:
    kind = p["kind"]
    cfg_kind = "openai_compatible" if kind == "ollama" else kind
    base = p.get("base_url") or KINDS[kind]["base_url"]
    key = secret_box.decrypt(p["secret_encrypted"]) if p.get("secret_encrypted") else None
    return ProviderConfig(kind=cfg_kind, api_key=key, model=model, base_url=base, api_version=p.get("api_version"),
                          temperature=temperature, max_tokens=max_tokens, timeout_seconds=int(p.get("timeout_seconds") or 60))


def model_key(provider_id: str, model: str) -> str:
    """Name of the vector space: vectors from different engines/models never share a search space."""
    return f"rag:{provider_id[:8]}:{model}"[:160]


# --------------------------------------------------------------------------------------------- tenant overrides
def get_tenant(db: Session, tenant_id: uuid.UUID) -> dict[str, Any]:
    row = db.scalar(select(TenantSetting).where(TenantSetting.tenant_id == tenant_id, TenantSetting.key == TENANT_KEY))
    return dict(row.value) if row and isinstance(row.value, dict) else {}


def save_tenant(db: Session, tenant_id: uuid.UUID, value: dict[str, Any]) -> None:
    row = db.scalar(select(TenantSetting).where(TenantSetting.tenant_id == tenant_id, TenantSetting.key == TENANT_KEY))
    if row is None:
        db.add(TenantSetting(tenant_id=tenant_id, key=TENANT_KEY, value=value))
    else:
        row.value = value


# ---------------------------------------------------------------------------------------------- effective view
@dataclass
class Chain:
    provider_id: str
    provider_name: str
    model: str
    cfg: ProviderConfig
    input_price: float | None = None   # per 1 000 tokens, optional (cost estimate)
    output_price: float | None = None


@dataclass
class Effective:
    llm: list[Chain] = field(default_factory=list)      # primary then fallback
    embedding: Chain | None = None
    embedding_key: str | None = None
    batch_size: int = 32
    dimensions: int | None = None
    max_input_chars: int = 8000
    retrieval: dict[str, Any] = field(default_factory=dict)


def _chain(p: dict[str, Any] | None, model: str | None, **kw: Any) -> Chain | None:
    if not p or not p.get("enabled", True) or not model:
        return None
    if KINDS.get(p.get("kind", ""), {}).get("needs_key") and not p.get("secret_encrypted"):
        return None
    return Chain(p["id"], p.get("name") or p["kind"], model, provider_config(p, model, **kw),
                 p.get("input_price"), p.get("output_price"))


def effective(db: Session, tenant_id: uuid.UUID | None) -> Effective | None:
    """``None`` = the engine is off (globally or for this tenant): existing behaviour applies."""
    s = get_settings(db)
    if not s["enabled"]:
        return None
    t = get_tenant(db, tenant_id) if tenant_id else {}
    if t.get("opt_out"):
        return None
    eff = Effective(retrieval={**s["retrieval"], **{k: t[k] for k in TENANT_OVERRIDABLE if k in t}})
    primary = find_provider(db, s.get("llm_provider_id"))
    c = _chain(primary, s.get("llm_model") or (primary or {}).get("chat_model"), temperature=s.get("temperature"), max_tokens=int(s.get("max_tokens") or 1200))
    if c:
        eff.llm.append(c)
    fb_p = find_provider(db, s.get("fallback_provider_id"))
    fb = _chain(fb_p, s.get("fallback_model") or (fb_p or {}).get("chat_model"), temperature=s.get("temperature"), max_tokens=int(s.get("max_tokens") or 1200))
    if fb and (not c or fb.provider_id != c.provider_id or fb.model != c.model):
        eff.llm.append(fb)
    e = s["embedding"]
    ep = find_provider(db, e.get("provider_id"))
    if ep and KINDS.get(ep.get("kind", ""), {}).get("embeddings"):
        ec = _chain(ep, e.get("model") or ep.get("embedding_model"))
        if ec:
            eff.embedding, eff.embedding_key = ec, model_key(ec.provider_id, ec.model)
    eff.batch_size, eff.dimensions, eff.max_input_chars = int(e.get("batch_size") or 32), e.get("dimensions"), int(e.get("max_input_chars") or 8000)
    return eff


# --------------------------------------------------------------------------------------------------- validation
def validate_settings(body: dict[str, Any], providers: list[dict[str, Any]]) -> dict[str, Any]:
    ids = {p["id"] for p in providers}
    for k in ("llm_provider_id", "fallback_provider_id"):
        if body.get(k) and body[k] not in ids:
            raise ValidationFailed("Fournisseur inconnu", code="rag_unknown_provider")
    e = body.get("embedding") or {}
    if e.get("provider_id"):
        p = next((x for x in providers if x["id"] == e["provider_id"]), None)
        if p is None:
            raise ValidationFailed("Fournisseur d'embeddings inconnu", code="rag_unknown_provider")
        if not KINDS[p["kind"]]["embeddings"]:
            raise ValidationFailed(f"{KINDS[p['kind']]['name']} ne propose pas d'embeddings", code="rag_no_embeddings")
    r = body.get("retrieval") or {}
    if r.get("chunk_overlap", 0) * 2 > r.get("chunk_size", 1200):
        raise ValidationFailed("Le chevauchement doit rester inférieur à la moitié de la taille des passages", code="rag_overlap_too_large")
    if body.get("enabled") and not body.get("llm_provider_id"):
        raise ValidationFailed("Choisissez le fournisseur par défaut avant d'activer le moteur", code="rag_default_provider_required")
    return body
