"""RAG orchestrator: provider-independent generation with logged fallback, embeddings, reranking, usage log.

Nothing here knows a vendor: providers are reached through :mod:`app.ai.providers` (one interface for OpenAI,
Anthropic, Azure OpenAI, Gemini, Ollama / OpenAI-compatible). Document content is never written to logs.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Iterator
from typing import Any

from sqlalchemy.orm import Session

from app.ai.providers import AIProviderError, Completion, complete, embed, stream
from app.core.logging import get_logger
from app.models import RagUsageLog
from app.rag.config import Chain, Effective

log = get_logger(__name__)


def _cost(chain: Chain, tin: int, tout: int) -> float | None:
    if chain.input_price is None and chain.output_price is None:
        return None
    return round((tin / 1000) * float(chain.input_price or 0) + (tout / 1000) * float(chain.output_price or 0), 6)


def record(db: Session, *, tenant_id: uuid.UUID | None, user_id: uuid.UUID | None, kind: str, chain: Chain, status: str,
           input_tokens: int = 0, output_tokens: int = 0, latency_ms: int | None = None, error: str | None = None) -> None:
    db.add(RagUsageLog(tenant_id=tenant_id, user_id=user_id, kind=kind, provider=chain.provider_name[:120], model=chain.model[:160],
                       status=status, input_tokens=input_tokens, output_tokens=output_tokens, latency_ms=latency_ms,
                       cost=_cost(chain, input_tokens, output_tokens) if status == "ok" else None,
                       error=(error or "")[:500] or None))


def embed_texts(db: Session, eff: Effective, texts: list[str], *, tenant_id: uuid.UUID | None, user_id: uuid.UUID | None = None) -> list[list[float]]:
    assert eff.embedding is not None
    out: list[list[float]] = []
    for start in range(0, len(texts), max(1, eff.batch_size)):
        batch = [t[: eff.max_input_chars] for t in texts[start:start + eff.batch_size]]
        try:
            res = embed(eff.embedding.cfg, batch)
        except AIProviderError as exc:
            record(db, tenant_id=tenant_id, user_id=user_id, kind="embedding", chain=eff.embedding, status="error", error=str(exc))
            raise
        if eff.dimensions and res.vectors and len(res.vectors[0]) != int(eff.dimensions):
            msg = f"Dimensions reçues {len(res.vectors[0])}, attendues {eff.dimensions}"
            record(db, tenant_id=tenant_id, user_id=user_id, kind="embedding", chain=eff.embedding, status="error", error=msg)
            raise AIProviderError(msg)
        record(db, tenant_id=tenant_id, user_id=user_id, kind="embedding", chain=eff.embedding, status="ok",
               input_tokens=res.input_tokens, latency_ms=res.latency_ms)
        out.extend(res.vectors)
    return out


def generate(db: Session, eff: Effective, system: str, user: str, *, tenant_id: uuid.UUID | None, user_id: uuid.UUID | None,
             json_mode: bool = True) -> tuple[Completion, Chain]:
    """Primary provider, then the configured fallback. Every switch is logged (never silent)."""
    if not eff.llm:
        raise AIProviderError("Aucun fournisseur de génération configuré pour le moteur RAG")
    last: Exception | None = None
    for i, chain in enumerate(eff.llm):
        try:
            c = complete(chain.cfg, system, user, json_mode=json_mode)
        except AIProviderError as exc:
            last = exc
            record(db, tenant_id=tenant_id, user_id=user_id, kind="query", chain=chain, status="error", error=str(exc))
            if i + 1 < len(eff.llm):
                nxt = eff.llm[i + 1]
                log.warning("rag_fallback", extra={"tenant_id": str(tenant_id) if tenant_id else None, "provider": chain.provider_name,
                                                   "fallback": nxt.provider_name, "error": str(exc)[:200]})
                record(db, tenant_id=tenant_id, user_id=user_id, kind="fallback", chain=nxt, status="ok",
                       error=f"Bascule depuis {chain.provider_name} : {str(exc)[:200]}")
            continue
        record(db, tenant_id=tenant_id, user_id=user_id, kind="query", chain=chain, status="ok",
               input_tokens=c.input_tokens, output_tokens=c.output_tokens, latency_ms=c.latency_ms)
        return c, chain
    raise AIProviderError(str(last) if last else "Aucun fournisseur n'a répondu")


class RagStream:
    """Same contract as ``ai_service.PreparedStream`` (``iter`` / ``finish`` / ``completion``), on the RAG providers."""

    def __init__(self, eff: Effective, system: str, user: str) -> None:
        self.eff, self.system, self.user = eff, system, user
        self.completion: Completion | None = None
        self.used: Chain | None = None
        self.errors: list[tuple[Chain, str]] = []

    def iter(self) -> Iterator[str]:
        for chain in self.eff.llm:
            holder: dict[str, Any] = {}
            started = False
            try:
                for delta in stream(chain.cfg, self.system, self.user, holder):
                    started = True
                    yield delta
                self.completion, self.used = holder.get("completion"), chain
                return
            except AIProviderError as exc:
                self.errors.append((chain, str(exc)))
                if started:  # never switch provider in the middle of an answer
                    raise
        raise AIProviderError(self.errors[-1][1] if self.errors else "Aucun fournisseur configuré")

    def finish(self, db: Session, *, tenant_id: uuid.UUID, key: str, feature: str, user_id: uuid.UUID | None) -> int:
        for chain, error in self.errors:
            record(db, tenant_id=tenant_id, user_id=user_id, kind="query", chain=chain, status="error", error=error)
        if self.errors and self.used is not None:
            record(db, tenant_id=tenant_id, user_id=user_id, kind="fallback", chain=self.used, status="ok",
                   error=f"Bascule depuis {self.errors[0][0].provider_name}")
        if self.used is not None and self.completion is not None:
            record(db, tenant_id=tenant_id, user_id=user_id, kind="query", chain=self.used, status="ok",
                   input_tokens=self.completion.input_tokens, output_tokens=self.completion.output_tokens,
                   latency_ms=self.completion.latency_ms)
        return 0  # platform engine: billed by the Pilot, not on the tenant's AI credits


_WORD = re.compile(r"[\wÀ-ÿ]{3,}")


def rerank(question: str, hits: list[Any]) -> list[Any]:
    """Lexical reranking: fused score + share of the question's significant words found in the passage."""
    words = {w.lower() for w in _WORD.findall(question)}
    if not words:
        return hits

    def score(h: Any) -> float:
        text = h.chunk.text.lower()
        coverage = sum(1 for w in words if w in text) / len(words)
        return h.score * 50 + coverage + (h.similarity or 0) * 0.5

    return sorted(hits, key=score, reverse=True)
