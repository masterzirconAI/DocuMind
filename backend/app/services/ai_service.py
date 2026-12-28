"""AI orchestration: provider resolution, prompt resolution & rendering, quota, fallback, usage ledger.

Every call — successful or failed — is written to ``ai_usage_events`` under an idempotency key,
so a retried pipeline step never bills twice. Costs come from the versioned platform price list.
"""

from __future__ import annotations

import json
import math
import re
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.ai.default_prompts import DEFAULT_PROMPTS
from app.ai.providers import AIProviderError, Completion, ProviderConfig, complete
from app.core.errors import NotFound, QuotaExceeded, ValidationFailed
from app.core.logging import get_logger
from app.models import (
    AIModelPrice,
    AIPrompt,
    AIPromptVersion,
    AIProvider,
    AIUsageEvent,
    PromptStatus,
    SystemSetting,
    TenantSetting,
)
from app.security.secrets import decrypt
from app.services import tenant_service

log = get_logger(__name__)
_VAR = re.compile(r"\{\{\s*([a-z_][a-z0-9_]*)\s*\}\}")


class AINotConfigured(Exception):
    pass


@dataclass
class AIResult:
    data: dict[str, Any] | None
    text: str
    completion: Completion
    provider: AIProvider
    prompt_version: AIPromptVersion
    cost: Decimal | None
    credits: int


# ----------------------------------------------------------------- settings
def get_setting(db: Session, tenant_id: uuid.UUID, key: str, default: Any = None) -> Any:
    """Platform default → tenant override."""
    t = db.scalar(select(TenantSetting.value).where(TenantSetting.tenant_id == tenant_id, TenantSetting.key == key))
    if t is not None:
        return t
    s = db.scalar(select(SystemSetting.value).where(SystemSetting.key == key))
    return s if s is not None else default


# ---------------------------------------------------------------- providers
def own_provider(db: Session, tenant_id: uuid.UUID) -> AIProvider | None:
    """The organisation's own default provider (the platform-managed OpenRouter rows excluded)."""
    from app.services import openrouter_service as orr

    rows = db.scalars(select(AIProvider).where(AIProvider.tenant_id == tenant_id, AIProvider.is_active.is_(True))
                      .order_by(AIProvider.is_default.desc(), AIProvider.created_at))
    return next((p for p in rows if not orr.is_managed(p)), None)


def active_provider(db: Session, tenant_id: uuid.UUID, provider_id: uuid.UUID | None = None,
                    feature: str | None = None) -> AIProvider | None:
    """Explicit provider if asked; otherwise the organisation's own provider, or the platform's OpenRouter
    (free tier for processing, paid tier for interactive work when configured) — so there is always one."""
    from app.services import openrouter_service as orr

    stmt = select(AIProvider).where(AIProvider.tenant_id == tenant_id, AIProvider.is_active.is_(True))
    if provider_id:
        return db.scalar(stmt.where(AIProvider.id == provider_id))
    return orr.pick(db, tenant_id, feature, own_provider(db, tenant_id))


def fallback_chain(db: Session, tenant_id: uuid.UUID, provider: AIProvider) -> list[AIProvider]:
    """Provider, its configured fallback, then the free OpenRouter tier (automatic switch)."""
    from app.services import openrouter_service as orr

    chain = [provider]
    if provider.fallback_provider_id:
        fb = active_provider(db, tenant_id, provider.fallback_provider_id)
        if fb is not None and fb.id != provider.id:
            chain.append(fb)
    for fb in orr.platform_fallbacks(db, tenant_id, provider):  # OpenRouter free tier, then the free providers
        if all(fb.id != c.id for c in chain):
            chain.append(fb)
    return chain


def provider_config(p: AIProvider, model: str | None = None, *, feature: str | None = None,
                    need_tokens: int = 0) -> ProviderConfig:
    from app.services import openrouter_service as orr

    if orr.is_managed(p):
        return orr.build_config(p, model, feature=feature, need_tokens=need_tokens)
    return ProviderConfig(
        kind=p.kind.value, api_key=decrypt(p.api_key_encrypted) if p.api_key_encrypted else None,
        model=model or p.default_model, base_url=p.base_url, api_version=p.api_version,
        temperature=p.temperature, max_tokens=p.max_tokens, timeout_seconds=p.timeout_seconds,
    )


# ------------------------------------------------------------------ prompts
def ensure_default_prompts(db: Session) -> None:
    """Create platform default prompts (published v1) if missing. Idempotent."""
    for spec in DEFAULT_PROMPTS:
        prompt = db.scalar(select(AIPrompt).where(AIPrompt.tenant_id.is_(None), AIPrompt.code == spec["code"]))
        if prompt is not None:
            continue
        prompt = AIPrompt(tenant_id=None, code=spec["code"], name=spec["name"], category=spec["category"],
                          description=spec["description"], published_version=1)
        prompt.versions.append(AIPromptVersion(
            tenant_id=None, version=1, status=PromptStatus.published, system_prompt=spec["system_prompt"],
            user_template=spec["user_template"], variables=spec["variables"], published_at=datetime.now(UTC),
            output_format=spec.get("output_format", "json"), notes="Version plateforme initiale"))
        db.add(prompt)
    db.flush()


def resolve_prompt(db: Session, tenant_id: uuid.UUID, code: str) -> AIPromptVersion:
    """Tenant's published override if any, else the platform default."""
    for owner in (tenant_id, None):
        cond = AIPrompt.tenant_id.is_(None) if owner is None else AIPrompt.tenant_id == owner
        prompt = db.scalar(select(AIPrompt).where(cond, AIPrompt.code == code))
        if prompt is not None and prompt.published_version is not None:
            version = next((v for v in prompt.versions if v.version == prompt.published_version), None)
            if version is not None:
                return version
    raise NotFound(f"No published prompt for '{code}'")


def render(template: str, variables: dict[str, Any]) -> str:
    def sub(m: re.Match[str]) -> str:
        value = variables.get(m.group(1), "")
        return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    return _VAR.sub(sub, template)


def neutralise(content: str, limit: int) -> str:
    """Keep the document inside its delimiters (no early closing tag) and bounded."""
    content = re.sub(r"<(/?)\s*(documents?)\s*>", lambda m: f"</ {m.group(2)}>" if m.group(1) else f"< {m.group(2)}>",
                     content, flags=re.IGNORECASE)
    return content[:limit]


def parse_json(text: str) -> dict[str, Any] | None:
    cleaned = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.MULTILINE).strip()
    for candidate in (cleaned, cleaned[cleaned.find("{"): cleaned.rfind("}") + 1] if "{" in cleaned else ""):
        if not candidate:
            continue
        try:
            value = json.loads(candidate)
            return value if isinstance(value, dict) else None
        except json.JSONDecodeError:
            continue
    return None


# -------------------------------------------------------------- usage/costs
def price_for(db: Session, kind: str, model: str, at: datetime) -> AIModelPrice | None:
    return db.scalar(select(AIModelPrice).where(AIModelPrice.provider_kind == kind, AIModelPrice.model == model,
                                                AIModelPrice.effective_from <= at)
                     .order_by(AIModelPrice.effective_from.desc()).limit(1))


def compute_cost(price: AIModelPrice | None, tin: int, tout: int) -> tuple[Decimal | None, int]:
    """1 credit = 0.001 USD of estimated cost; without a configured price, 1 credit per 1,000 tokens."""
    if price is None:
        return None, max(1, math.ceil((tin + tout) / 1000)) if (tin + tout) else 0
    cost = (Decimal(tin) * price.input_per_mtok + Decimal(tout) * price.output_per_mtok) / Decimal(1_000_000)
    return cost.quantize(Decimal("0.000001")), max(1, math.ceil(cost * 1000))


def credits_used_this_month(db: Session, tenant_id: uuid.UUID) -> int:
    start = datetime.now(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return int(db.scalar(select(func.coalesce(func.sum(AIUsageEvent.credits), 0)).where(
        AIUsageEvent.tenant_id == tenant_id, AIUsageEvent.created_at >= start)) or 0)


def check_quota(db: Session, tenant_id: uuid.UUID) -> None:
    limit = tenant_service.get_quota(db, tenant_id, "ai_credits_monthly")
    if limit is not None and credits_used_this_month(db, tenant_id) >= limit:
        raise QuotaExceeded("Monthly AI credit quota reached for this organisation", code="ai_quota_exceeded",
                            details={"limit": limit})


def record_usage(db: Session, *, tenant_id: uuid.UUID, key: str, feature: str, provider: AIProvider, model: str,
                 prompt: AIPromptVersion | None, document_id: uuid.UUID | None, user_id: uuid.UUID | None,
                 completion: Completion | None, error: str | None) -> tuple[Decimal | None, int]:
    tin = completion.input_tokens if completion else 0
    tout = completion.output_tokens if completion else 0
    price = price_for(db, provider.kind.value, model, datetime.now(UTC))
    cost, credits = compute_cost(price, tin, tout)
    stmt = insert(AIUsageEvent).values(
        tenant_id=tenant_id, idempotency_key=key[:200], user_id=user_id, feature=feature, provider_id=provider.id,
        provider_kind=provider.kind.value, model=model, prompt_code=prompt.prompt.code if prompt else None,
        prompt_version=prompt.version if prompt else None, document_id=document_id,
        status="error" if error else "success", input_tokens=tin, output_tokens=tout,
        latency_ms=completion.latency_ms if completion else None, estimated_cost=cost,
        price_id=price.id if price else None, credits=credits, error=(error or None) and error[:1000],
    ).on_conflict_do_nothing(index_elements=["idempotency_key"])
    db.execute(stmt)
    return cost, credits


# --------------------------------------------------------------------- run
def _note_health(cfg: ProviderConfig, completion: Completion | None, error: AIProviderError | None) -> None:
    """Router health for the platform gateway: the model that answered succeeds; the models OpenRouter skipped
    before it, or the first one of a failed request, fail."""
    from app.services import ai_router
    from app.services import openrouter_service as orr

    chain = list((cfg.extra_body or {}).get("models") or [cfg.model])
    if completion is not None:
        used = completion.model or chain[0]
        for m in chain:
            if m == used or m == orr.FREE_ROUTER or used.startswith(m.removesuffix(":free")):
                break
            ai_router.record_failure(m, "skipped by the gateway", soft=True)
        ai_router.record_success(used, completion.latency_ms)
    elif error is not None and chain:
        ai_router.record_failure(chain[0], str(error), error.status)


def run_prompt(db: Session, tenant_id: uuid.UUID, *, prompt_code: str | None = None,
               prompt_version: AIPromptVersion | None = None, variables: dict[str, Any], feature: str,
               idempotency_key: str, document_id: uuid.UUID | None = None, user_id: uuid.UUID | None = None,
               provider_id: uuid.UUID | None = None, model: str | None = None) -> AIResult:
    from app.services import ai_router
    from app.services import openrouter_service as orr

    provider = active_provider(db, tenant_id, provider_id, feature=feature)
    if provider is None:
        raise AINotConfigured("No active AI provider configured for this organisation")
    check_quota(db, tenant_id)
    version = prompt_version or resolve_prompt(db, tenant_id, prompt_code or "")
    system = render(version.system_prompt, variables)
    user = render(version.user_template, variables)
    json_mode = version.output_format == "json"
    opt = orr.config(db)["optimize"]
    if opt.get("compact"):  # token optimisation: same meaning, fewer tokens
        user, saved = ai_router.compact(user)
        ai_router.count("compact_chars", saved)

    ckey = None
    if opt.get("cache") and json_mode and feature in ai_router.CACHEABLE and not provider_id and not model:
        ckey = ai_router.cache_key(tenant_id, version.id, version.version, system, user)
        hit = ai_router.cache_get(ckey)
        # a new run on the same document wants a fresh answer (re-processing, retry after a poor result):
        # the cache serves identical texts in other documents (duplicates, copies, re-imports)
        if hit and document_id is not None and hit.get("document_id") == str(document_id):
            hit = None
        if hit and (data := parse_json(hit["text"])) is not None:
            completion = Completion(text=hit["text"], input_tokens=0, output_tokens=0, latency_ms=0, model=hit.get("model") or "cache")
            stmt = insert(AIUsageEvent).values(
                tenant_id=tenant_id, idempotency_key=f"{idempotency_key}:cache"[:200], user_id=user_id, feature=feature,
                provider_id=provider.id, provider_kind=provider.kind.value, model=completion.model, prompt_code=version.prompt.code,
                prompt_version=version.version, document_id=document_id, status="cached", input_tokens=0, output_tokens=0,
                latency_ms=0, estimated_cost=None, price_id=None, credits=0, error=None,
            ).on_conflict_do_nothing(index_elements=["idempotency_key"])
            db.execute(stmt)
            ai_router.count("cache_hits")
            ai_router.count("cache_tokens", int(hit.get("tokens") or 0))
            return AIResult(data=data, text=hit["text"], completion=completion, provider=provider, prompt_version=version,
                            cost=None, credits=0)

    chain = fallback_chain(db, tenant_id, provider)
    last_error: AIProviderError | None = None
    for i, current in enumerate(chain):
        managed = orr.is_managed(current)
        used_model = model if (model and i == 0 and not managed) else (
            version.model if i == 0 and version.model and not managed else current.default_model)
        key = f"{idempotency_key}:{current.id}"
        attempts = 2 if managed else 1  # managed: one re-route after a failure (cooling models are skipped)
        tried: list[str] = []
        for attempt in range(attempts):
            if managed:
                need = ai_router.estimate_tokens(system, user) + orr.expected_output(db, current, feature)
                cfg = provider_config(current, used_model, feature=feature, need_tokens=need)
                if attempt and cfg.model in tried:
                    break
                tried.append(cfg.model)
            else:
                cfg = provider_config(current, used_model)
            sys_msg, user_msg = system, user
            if managed:  # token management: the prompt must fit the model's window
                sys_msg, user_msg, cut = orr.fit(system, user, orr.prompt_budget_chars(db, cfg))
                if cut:
                    ai_router.count("truncated")
            try:
                completion = complete(cfg, sys_msg, user_msg, json_mode=json_mode)
            except AIProviderError as exc:
                if managed:
                    _note_health(cfg, None, exc)
                record_usage(db, tenant_id=tenant_id, key=f"{key}:{attempt}" if attempt else key, feature=feature,
                             provider=current, model=cfg.model if managed else used_model, prompt=version,
                             document_id=document_id, user_id=user_id, completion=None, error=str(exc))
                log.warning("ai_provider_failed", extra={"provider": current.kind.value, "error": str(exc)})
                last_error = exc
                if attempt == 0 and managed:
                    ai_router.count("rerouted")
                continue
            if managed:
                _note_health(cfg, completion, None)
            cost, credits = record_usage(db, tenant_id=tenant_id, key=f"{key}:{attempt}" if attempt else key, feature=feature,
                                         provider=current, model=(completion.model or cfg.model) if managed else used_model,
                                         prompt=version, document_id=document_id, user_id=user_id, completion=completion, error=None)
            data = parse_json(completion.text) if json_mode else None
            if ckey and data is not None:
                ai_router.cache_put(ckey, completion.text, completion.input_tokens + completion.output_tokens,
                                    completion.model or cfg.model, int(opt.get("cache_ttl_hours") or 72), document_id)
            return AIResult(data=data, text=completion.text, completion=completion, provider=current,
                            prompt_version=version, cost=cost, credits=credits)
    assert last_error is not None
    raise last_error


def build_document_content(pages: list[tuple[int, str]], limit: int) -> str:
    return neutralise("\n\n".join(f"[[page {n}]]\n{t}" for n, t in pages if t), limit)


def validate_prompt_template(system: str, user: str) -> list[str]:
    names = sorted(set(_VAR.findall(system)) | set(_VAR.findall(user)))
    if "document_content" in names and "<document>" not in user:
        raise ValidationFailed("{{document_content}} must stay inside <document>…</document> delimiters")
    if "sources" in names and "<documents>" not in user:
        raise ValidationFailed("{{sources}} must stay inside <documents>…</documents> delimiters")
    return names


# ------------------------------------------------------------------ streaming
def _is_gateway(cfg: ProviderConfig) -> bool:
    from app.services import openrouter_service as orr

    return (cfg.base_url or "").rstrip("/") == orr.BASE_URL


class PreparedStream:
    """Prompt rendered and provider settings resolved while the request's session is open.
    Streaming touches no database; usage is recorded afterwards with ``finish`` in a fresh session."""

    def __init__(self, chain: list[tuple[uuid.UUID, str, ProviderConfig]], system: str, user: str,
                 version_id: uuid.UUID) -> None:
        self.chain, self.system, self.user, self.version_id = chain, system, user, version_id
        self.completion: Completion | None = None
        self.used: tuple[uuid.UUID, str] | None = None
        self.errors: list[tuple[uuid.UUID, str, str]] = []

    def iter(self) -> Iterator[str]:
        from app.ai.providers import stream

        for provider_id, model, cfg in self.chain:
            holder: dict[str, Any] = {}
            started = False
            try:
                for delta in stream(cfg, self.system, self.user, holder):
                    started = True
                    yield delta
                self.completion, self.used = holder["completion"], (provider_id, model)
                if _is_gateway(cfg):
                    _note_health(cfg, self.completion, None)
                    self.used = (provider_id, self.completion.model or cfg.model)
                return
            except AIProviderError as exc:
                self.errors.append((provider_id, model, str(exc)))
                if _is_gateway(cfg):
                    _note_health(cfg, None, exc)
                if started:  # never switch provider in the middle of an answer
                    raise
        raise AIProviderError(self.errors[-1][2] if self.errors else "No provider")

    def finish(self, db: Session, *, tenant_id: uuid.UUID, key: str, feature: str, user_id: uuid.UUID | None) -> int:
        version = db.get(AIPromptVersion, self.version_id)
        for provider_id, model, error in self.errors:
            prov = db.get(AIProvider, provider_id)
            if prov is not None:
                record_usage(db, tenant_id=tenant_id, key=f"{key}:{provider_id}:error", feature=feature, provider=prov,
                             model=model, prompt=version, document_id=None, user_id=user_id, completion=None, error=error)
        if self.completion is None or self.used is None:
            return 0
        prov = db.get(AIProvider, self.used[0])
        if prov is None:
            return 0
        _, credits = record_usage(db, tenant_id=tenant_id, key=f"{key}:{prov.id}", feature=feature, provider=prov,
                                  model=self.used[1], prompt=version, document_id=None, user_id=user_id,
                                  completion=self.completion, error=None)
        return credits


def prepare_stream(db: Session, tenant_id: uuid.UUID, *, prompt_code: str, variables: dict[str, Any]) -> PreparedStream:
    from app.services import ai_router
    from app.services import openrouter_service as orr

    feature = prompt_code.split("_")[0] if prompt_code else None
    provider = active_provider(db, tenant_id, feature=feature)
    if provider is None:
        raise AINotConfigured("No active AI provider configured for this organisation")
    check_quota(db, tenant_id)
    version = resolve_prompt(db, tenant_id, prompt_code)
    system, user = render(version.system_prompt, variables), render(version.user_template, variables)
    if orr.config(db)["optimize"].get("compact"):
        user, saved = ai_router.compact(user)
        ai_router.count("compact_chars", saved)
    need = ai_router.estimate_tokens(system, user)
    chain = []
    for i, current in enumerate(fallback_chain(db, tenant_id, provider)):
        managed = orr.is_managed(current)
        model = version.model if (i == 0 and version.model and not managed) else current.default_model
        cfg = (provider_config(current, model, feature=feature, need_tokens=need + orr.expected_output(db, current, feature))
               if managed else provider_config(current, model))
        chain.append((current.id, model, cfg))
    budgets = [orr.prompt_budget_chars(db, c) for pid, _, c in chain
               if (p := db.get(AIProvider, pid)) is not None and orr.is_managed(p)]
    if budgets:  # one prompt for the whole chain: fit the smallest window
        system, user, _ = orr.fit(system, user, min(budgets))
    return PreparedStream(chain, system, user, version.id)
