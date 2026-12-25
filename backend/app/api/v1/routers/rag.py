"""RAG engine: Pilot administration (activation, providers, embeddings, retrieval, monitoring), tenant overrides,
and a stateless query endpoint. Disabled by default; when off, existing behaviour is unchanged."""

from __future__ import annotations

import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai.providers import AIProviderError, complete, embed
from app.core.errors import Conflict, NotFound, ValidationFailed
from app.core.rate_limit import hit
from app.database.session import get_db, set_session_tenant
from app.models import Document, DocumentChunk, RagUsageLog, Tenant
from app.models.ged import DocumentStatus
from app.rag import config as rc
from app.rag.orchestrator import generate, record
from app.security import secrets as secret_box
from app.security.context import Principal, require, require_platform
from app.services import ai_service, knowledge_service

router = APIRouter(tags=["RAG"])
Kind = Literal["openai", "anthropic", "azure_openai", "gemini", "ollama", "openai_compatible"]


def _bypass(db: Session) -> None:
    set_session_tenant(db, None, bypass_rls=True)


# --------------------------------------------------------------------------------------------------- settings
class Embedding(BaseModel):
    provider_id: str | None = None
    model: str | None = Field(default=None, max_length=120)
    dimensions: int | None = Field(default=None, ge=2, le=8192)
    batch_size: int = Field(default=32, ge=1, le=256)
    max_input_chars: int = Field(default=8000, ge=500, le=100_000)
    strategy: Literal["on_ingest", "manual"] = "on_ingest"


class Retrieval(BaseModel):
    chunk_size: int = Field(default=1200, ge=200, le=4000)
    chunk_overlap: int = Field(default=150, ge=0, le=2000)
    top_k: int = Field(default=8, ge=1, le=30)
    min_similarity: float = Field(default=0.25, ge=0, le=0.95)
    hybrid: bool = True
    rerank: bool = False
    max_context_chars: int = Field(default=30000, ge=2000, le=120_000)
    include_metadata: bool = True
    citations: bool = True


class SettingsIn(BaseModel):
    enabled: bool = False
    llm_provider_id: str | None = None
    llm_model: str | None = Field(default=None, max_length=120)
    fallback_provider_id: str | None = None
    fallback_model: str | None = Field(default=None, max_length=120)
    temperature: float = Field(default=0.1, ge=0, le=1.5)
    max_tokens: int = Field(default=1200, ge=128, le=8000)
    embedding: Embedding = Field(default_factory=Embedding)
    retrieval: Retrieval = Field(default_factory=Retrieval)


@router.get("/platform/rag/settings")
def get_settings(_: Principal = Depends(require_platform("platform:read")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    _bypass(db)
    eff = rc.effective(db, None)
    s = rc.get_settings(db)
    return {"settings": s, "providers": [rc.public_provider(p) for p in rc.get_providers(db)], "kinds": rc.KINDS,
            "status": _status(s, eff), "tenant_overridable": list(rc.TENANT_OVERRIDABLE)}


def _status(s: dict[str, Any], eff: rc.Effective | None) -> dict[str, Any]:
    if not s["enabled"] or eff is None:
        return {"state": "disabled", "label": "Désactivé : Lina et la recherche utilisent les réglages de chaque organisation."}
    if not eff.llm:
        return {"state": "degraded", "label": "Activé, mais aucun fournisseur de génération n'est utilisable (clé manquante ou fournisseur désactivé)."}
    emb = f" · embeddings {eff.embedding.provider_name} / {eff.embedding.model}" if eff.embedding else " · recherche par mots-clés (pas d'embeddings)"
    fb = f" · secours {eff.llm[1].provider_name}" if len(eff.llm) > 1 else ""
    return {"state": "active", "label": f"Actif : {eff.llm[0].provider_name} / {eff.llm[0].model}{fb}{emb}"}


@router.put("/platform/rag/settings")
def put_settings(body: SettingsIn, p: Principal = Depends(require_platform("platform:administer")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    _bypass(db)
    providers = rc.get_providers(db)
    data = rc.validate_settings(body.model_dump(), providers)
    before = rc.get_settings(db)
    emb_before = {k: before["embedding"].get(k) for k in ("provider_id", "model", "dimensions")}
    emb_after = {k: data["embedding"].get(k) for k in ("provider_id", "model", "dimensions")}
    data["version"] = int(before.get("version", 1)) + 1
    data["embedding_version"] = int(before.get("embedding_version", 1)) + (1 if emb_before != emb_after else 0)
    rc.save_settings(db, data)
    reindex = (emb_before != emb_after or before["retrieval"]["chunk_size"] != data["retrieval"]["chunk_size"]
               or before["retrieval"]["chunk_overlap"] != data["retrieval"]["chunk_overlap"]) and data["enabled"]
    if before["enabled"] != data["enabled"] and data["enabled"]:
        reindex = True
    p.audit(db, "platform.rag.settings", resource_type="system", resource_id=None,
            details={"enabled": data["enabled"], "llm": data.get("llm_provider_id"), "fallback": data.get("fallback_provider_id"),
                     "embedding": emb_after, "version": data["version"], "reindex": reindex})
    db.commit()
    queued = _queue_reindex(db) if reindex else 0
    return {**get_settings(p, db), "reindex_queued": queued}


def _queue_reindex(db: Session, tenant_id: uuid.UUID | None = None) -> int:
    """Controlled reindexing: every live document is re-chunked and re-embedded in the background; old vectors stay
    in their own model space and are never mixed with the new ones."""
    from app.workers.celery_app import enqueue_indexing

    _bypass(db)
    q = select(Document.tenant_id, Document.id).where(Document.deleted_at.is_(None), Document.status != DocumentStatus.failed)
    if tenant_id:
        q = q.where(Document.tenant_id == tenant_id)
    rows = db.execute(q.limit(200_000)).all()
    skip = {t for t in {r[0] for r in rows} if rc.get_tenant(db, t).get("opt_out")}
    n = 0
    for tid, did in rows:
        if tid not in skip:
            enqueue_indexing(tid, did)
            n += 1
    return n


# -------------------------------------------------------------------------------------------------- providers
class ProviderIn(BaseModel):
    id: str | None = None
    kind: Kind
    name: str = Field(min_length=1, max_length=80)
    base_url: str | None = Field(default=None, max_length=300)
    api_version: str | None = Field(default=None, max_length=40)
    chat_model: str | None = Field(default=None, max_length=120)
    embedding_model: str | None = Field(default=None, max_length=120)
    enabled: bool = True
    secret: str | None = Field(default=None, max_length=4000)
    clear_secret: bool = False
    input_price: float | None = Field(default=None, ge=0, le=1000)
    output_price: float | None = Field(default=None, ge=0, le=1000)
    timeout_seconds: int = Field(default=60, ge=5, le=300)


def _validate_url(kind: str, url: str | None) -> str | None:
    from urllib.parse import urlparse

    from app.core.config import get_settings as app_settings

    if not url:
        if kind in ("azure_openai", "openai_compatible"):
            raise ValidationFailed("L'adresse du service est obligatoire pour ce fournisseur", code="rag_endpoint_required")
        return None
    u = urlparse(url.strip())
    dev = app_settings().environment in ("development", "test")
    if u.scheme not in ("https", "http") or not u.hostname:
        raise ValidationFailed("Adresse du service invalide", code="rag_endpoint_invalid")
    if u.scheme == "http" and kind != "ollama" and not dev:
        raise ValidationFailed("L'adresse doit être en HTTPS (seul Ollama auto-hébergé accepte HTTP)", code="rag_endpoint_invalid")
    if kind not in ("ollama",) and not dev:  # self-hosted Ollama may live on the private network by design
        from app.services.webhook_service import _forbid_private

        try:
            _forbid_private(u.hostname)
        except ValidationFailed as exc:
            raise ValidationFailed("L'adresse ne peut pas viser un réseau privé", code="rag_endpoint_invalid") from exc
    return url.strip().rstrip("/")


@router.put("/platform/rag/providers")
def upsert_provider(body: ProviderIn, p: Principal = Depends(require_platform("platform:administer")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    _bypass(db)
    providers = rc.get_providers(db)
    prev = next((x for x in providers if x["id"] == body.id), None) if body.id else None
    if body.id and prev is None:
        raise NotFound("Fournisseur introuvable")
    if not body.chat_model and not body.embedding_model:
        raise ValidationFailed("Indiquez au moins un modèle (génération ou embeddings)", code="rag_model_required")
    if body.embedding_model and not rc.KINDS[body.kind]["embeddings"]:
        raise ValidationFailed(f"{rc.KINDS[body.kind]['name']} ne propose pas d'embeddings", code="rag_no_embeddings")
    item: dict[str, Any] = {"id": prev["id"] if prev else str(uuid.uuid4()), "kind": body.kind, "name": body.name.strip(),
                            "base_url": _validate_url(body.kind, body.base_url), "api_version": body.api_version,
                            "chat_model": body.chat_model, "embedding_model": body.embedding_model, "enabled": body.enabled,
                            "input_price": body.input_price, "output_price": body.output_price, "timeout_seconds": body.timeout_seconds,
                            "last_test": prev.get("last_test") if prev and prev["kind"] == body.kind else None}
    secret = (body.secret or "").strip()
    if secret:
        item["secret_encrypted"], item["secret_hint"] = secret_box.encrypt(secret), secret_box.hint(secret)
    elif prev and prev.get("secret_encrypted") and not body.clear_secret and prev["kind"] == body.kind:
        item["secret_encrypted"], item["secret_hint"] = prev["secret_encrypted"], prev.get("secret_hint")
    if rc.KINDS[body.kind]["needs_key"] and not item.get("secret_encrypted"):
        raise ValidationFailed("La clé d'API de ce fournisseur est obligatoire", code="rag_secret_required")
    providers = [item if x["id"] == item["id"] else x for x in providers] if prev else [*providers, item]
    rc.save_providers(db, providers)
    p.audit(db, "platform.rag.provider", resource_type="system", resource_id=None,
            details={"provider": item["name"], "kind": item["kind"], "created": prev is None, "secret_changed": bool(secret)})
    db.commit()
    return rc.public_provider(item)


@router.delete("/platform/rag/providers/{provider_id}")
def delete_provider(provider_id: str, p: Principal = Depends(require_platform("platform:administer")), db: Session = Depends(get_db, scope="function")) -> dict[str, bool]:
    _bypass(db)
    s = rc.get_settings(db)
    if provider_id in (s.get("llm_provider_id"), s.get("fallback_provider_id"), s["embedding"].get("provider_id")):
        raise Conflict("Ce fournisseur est utilisé par le moteur : choisissez-en un autre avant de le supprimer", code="rag_provider_in_use")
    providers = [x for x in rc.get_providers(db) if x["id"] != provider_id]
    rc.save_providers(db, providers)
    p.audit(db, "platform.rag.provider_deleted", resource_type="system", resource_id=None, details={"provider_id": provider_id})
    db.commit()
    return {"ok": True}


@router.post("/platform/rag/providers/{provider_id}/test")
def test_provider(provider_id: str, p: Principal = Depends(require_platform("platform:administer")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    hit(f"rag-test:{p.user.id}", limit=20, window_seconds=600)
    _bypass(db)
    providers = rc.get_providers(db)
    prov = next((x for x in providers if x["id"] == provider_id), None)
    if prov is None:
        raise NotFound("Fournisseur introuvable")
    out: dict[str, Any] = {"chat": None, "embedding": None}
    if prov.get("chat_model"):
        chain = rc.Chain(prov["id"], prov["name"], prov["chat_model"], rc.provider_config(prov, prov["chat_model"], max_tokens=20))
        t0 = time.monotonic()
        try:
            c = complete(chain.cfg, "Réponds uniquement par OK.", "Test de connexion", json_mode=False)
            out["chat"] = {"status": "ok", "latency_ms": c.latency_ms, "model": c.model}
            record(db, tenant_id=None, user_id=p.user.id, kind="test", chain=chain, status="ok", input_tokens=c.input_tokens,
                   output_tokens=c.output_tokens, latency_ms=c.latency_ms)
        except AIProviderError as exc:
            out["chat"] = {"status": "error", "detail": str(exc)[:300], "latency_ms": int((time.monotonic() - t0) * 1000)}
            record(db, tenant_id=None, user_id=p.user.id, kind="test", chain=chain, status="error", error=str(exc))
    if prov.get("embedding_model"):
        chain = rc.Chain(prov["id"], prov["name"], prov["embedding_model"], rc.provider_config(prov, prov["embedding_model"]))
        try:
            e = embed(chain.cfg, ["Test de connexion Doctasens"])
            out["embedding"] = {"status": "ok", "latency_ms": e.latency_ms, "dimensions": len(e.vectors[0]) if e.vectors else 0}
            record(db, tenant_id=None, user_id=p.user.id, kind="test", chain=chain, status="ok", input_tokens=e.input_tokens, latency_ms=e.latency_ms)
        except AIProviderError as exc:
            out["embedding"] = {"status": "error", "detail": str(exc)[:300]}
            record(db, tenant_id=None, user_id=p.user.id, kind="test", chain=chain, status="error", error=str(exc))
    ok = all(v is None or v["status"] == "ok" for v in out.values())
    prov["last_test"] = {"status": "ok" if ok else "error", "at": datetime.now(UTC).isoformat(), "detail": out}
    rc.save_providers(db, [prov if x["id"] == provider_id else x for x in providers])
    db.commit()
    return {"status": "ok" if ok else "error", **out}


# ------------------------------------------------------------------------------------------------- monitoring
@router.get("/platform/rag/monitoring")
def monitoring(_: Principal = Depends(require_platform("platform:read")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    _bypass(db)
    eff = rc.effective(db, None)
    key = eff.embedding_key if eff and eff.embedding else None
    since = datetime.now(UTC) - timedelta(days=30)
    docs_live = db.scalar(select(func.count(Document.id)).where(Document.deleted_at.is_(None), Document.status != DocumentStatus.failed)) or 0
    indexed = db.scalar(select(func.count(func.distinct(DocumentChunk.document_id)))) or 0
    chunks = db.scalar(select(func.count(DocumentChunk.id))) or 0
    embedded = db.scalar(select(func.count(DocumentChunk.id)).where(DocumentChunk.embedding_model == key)) or 0 if key else 0
    embedded_docs = db.scalar(select(func.count(func.distinct(DocumentChunk.document_id))).where(DocumentChunk.embedding_model == key)) or 0 if key else 0
    q = select(func.count(RagUsageLog.id), func.coalesce(func.sum(RagUsageLog.input_tokens), 0), func.coalesce(func.sum(RagUsageLog.output_tokens), 0),
               func.avg(RagUsageLog.latency_ms), func.coalesce(func.sum(RagUsageLog.cost), 0.0)).where(
        RagUsageLog.kind == "query", RagUsageLog.status == "ok", RagUsageLog.created_at >= since)
    n, tin, tout, avg, cost = db.execute(q).one()
    emb_tokens = db.scalar(select(func.coalesce(func.sum(RagUsageLog.input_tokens), 0)).where(
        RagUsageLog.kind == "embedding", RagUsageLog.status == "ok", RagUsageLog.created_at >= since)) or 0
    emb_cost = db.scalar(select(func.coalesce(func.sum(RagUsageLog.cost), 0.0)).where(RagUsageLog.kind == "embedding", RagUsageLog.created_at >= since)) or 0
    failed_idx = db.scalar(select(func.count(RagUsageLog.id)).where(RagUsageLog.kind == "embedding", RagUsageLog.status == "error",
                                                                    RagUsageLog.created_at >= datetime.now(UTC) - timedelta(days=7))) or 0
    last_ok = db.scalar(select(func.max(RagUsageLog.created_at)).where(RagUsageLog.kind == "embedding", RagUsageLog.status == "ok"))
    fallbacks = db.scalar(select(func.count(RagUsageLog.id)).where(RagUsageLog.kind == "fallback", RagUsageLog.created_at >= since)) or 0
    names = dict(db.execute(select(Tenant.id, Tenant.name)).tuples().all())
    errors = [{"at": r.created_at, "kind": r.kind, "provider": r.provider, "model": r.model, "error": r.error,
               "tenant": names.get(r.tenant_id) if r.tenant_id else None}
              for r in db.scalars(select(RagUsageLog).where(RagUsageLog.status == "error").order_by(RagUsageLog.created_at.desc()).limit(20))]
    per_tenant = db.execute(select(RagUsageLog.tenant_id, func.count(RagUsageLog.id)).where(
        RagUsageLog.kind == "query", RagUsageLog.status == "ok", RagUsageLog.created_at >= since, RagUsageLog.tenant_id.is_not(None))
        .group_by(RagUsageLog.tenant_id).order_by(func.count(RagUsageLog.id).desc()).limit(10)).all()
    return {"indexed_documents": indexed, "live_documents": docs_live, "pending_documents": max(0, docs_live - indexed),
            "chunks": chunks, "embedded_chunks": embedded, "embedded_documents": embedded_docs, "failed_indexing_7d": failed_idx,
            "requests_30d": n, "input_tokens_30d": int(tin), "output_tokens_30d": int(tout), "embedding_tokens_30d": int(emb_tokens),
            "estimated_cost_30d": round(float(cost) + float(emb_cost), 4), "avg_latency_ms": int(avg) if avg else None,
            "fallbacks_30d": fallbacks, "last_indexing_at": last_ok,
            "active_provider": f"{eff.llm[0].provider_name} / {eff.llm[0].model}" if eff and eff.llm else None,
            "embedding_provider": f"{eff.embedding.provider_name} / {eff.embedding.model}" if eff and eff.embedding else None,
            "providers": [{"id": x["id"], "name": x["name"], "kind": x["kind"], "enabled": x.get("enabled", True), "last_test": x.get("last_test")}
                          for x in rc.get_providers(db)],
            "errors": errors, "top_tenants": [{"tenant": names.get(t) if t else None, "requests": c} for t, c in per_tenant]}


@router.post("/platform/rag/reindex")
def reindex(tenant_id: uuid.UUID | None = None, p: Principal = Depends(require_platform("platform:administer")), db: Session = Depends(get_db, scope="function")) -> dict[str, int]:
    if not rc.get_settings(db)["enabled"]:
        raise Conflict("Activez le moteur RAG avant de lancer une réindexation", code="rag_disabled")
    n = _queue_reindex(db, tenant_id)
    p.audit(db, "platform.rag.reindex", resource_type="tenant" if tenant_id else "system", resource_id=tenant_id, details={"queued": n})
    db.commit()
    return {"queued": n}


# ------------------------------------------------------------------------------------------- tenant overrides
class TenantIn(BaseModel):
    opt_out: bool = False
    top_k: int | None = Field(default=None, ge=1, le=30)
    min_similarity: float | None = Field(default=None, ge=0, le=0.95)
    citations: bool | None = None
    include_metadata: bool | None = None


@router.get("/rag/tenant-settings")
def get_tenant_settings(p: Principal = Depends(require("tenant_settings:administer")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    s = rc.get_settings(db)
    return {"platform_enabled": s["enabled"], "defaults": {k: s["retrieval"][k] for k in rc.TENANT_OVERRIDABLE},
            "overrides": rc.get_tenant(db, p.tenant_id), "active": rc.effective(db, p.tenant_id) is not None}


@router.put("/rag/tenant-settings")
def put_tenant_settings(body: TenantIn, p: Principal = Depends(require("tenant_settings:administer")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    value = {k: v for k, v in body.model_dump().items() if v is not None}
    rc.save_tenant(db, p.tenant_id, value)
    p.audit(db, "rag.tenant_settings", resource_type="tenant", resource_id=p.tenant_id, details=value)
    db.commit()
    return get_tenant_settings(p, db)


# -------------------------------------------------------------------------------------------- query & status
class QueryIn(BaseModel):
    question: str = Field(min_length=2, max_length=2000)
    document_ids: list[uuid.UUID] = Field(default_factory=list, max_length=50)
    folder_id: uuid.UUID | None = None


@router.post("/rag/query")
def query(body: QueryIn, p: Principal = Depends(require("ai_assistant:read", "document:read")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    """Stateless grounded answer over the documents the user may open (sources verified, no invention)."""
    eff = rc.effective(db, p.tenant_id)
    if eff is None:
        raise Conflict("Le moteur RAG n'est pas activé pour votre organisation", code="rag_disabled")
    hit(f"rag-query:{p.user.id}", limit=30, window_seconds=60)
    scope = {"document_ids": [str(d) for d in body.document_ids], "folder_id": str(body.folder_id) if body.folder_id else None} \
        if body.document_ids or body.folder_id else None
    retrieval = knowledge_service.retrieve(db, p.tenant_id, body.question, limit=int(eff.retrieval["top_k"]), scope=scope,
                                           user_id=p.user.id, key=f"rag:{uuid.uuid4()}", answer=True)
    sources = []
    blocks = []
    per = max(400, int(eff.retrieval["max_context_chars"]) // max(1, len(retrieval.hits) or 1))
    for i, h in enumerate(retrieval.hits, start=1):
        ref = f"S{i}"
        sources.append({"ref": ref, "document_id": str(h.document.id), "title": h.document.title, "page_from": h.chunk.page_from,
                        "page_to": h.chunk.page_to, "excerpt": h.chunk.text[:400], "match": "+".join(h.sources), "similarity": h.similarity})
        head = f"[{ref}] « {h.document.title} » (p. {h.chunk.page_from}-{h.chunk.page_to})" if eff.retrieval.get("include_metadata", True) else f"[{ref}]"
        blocks.append(f"{head}\n{h.chunk.text[:per]}")
    base = {"semantic": retrieval.semantic, "sources_found": len(sources)}
    if not sources:
        db.commit()
        return {"answer": None, "insufficient": True, "sources": [], "message": "Aucun passage pertinent dans les documents auxquels vous avez accès.", **base}
    version = ai_service.resolve_prompt(db, p.tenant_id, "lina_answer")
    variables = {"question": ai_service.neutralise(body.question, 2000), "history": "(aucun)", "language": "français",
                 "sources": ai_service.neutralise("\n\n".join(blocks), int(eff.retrieval["max_context_chars"]))}
    try:
        c, chain = generate(db, eff, ai_service.render(version.system_prompt, variables), ai_service.render(version.user_template, variables),
                            tenant_id=p.tenant_id, user_id=p.user.id)
    except AIProviderError as exc:
        db.commit()
        raise ValidationFailed(f"Le fournisseur IA n'a pas répondu : {exc}", code="ai_provider_error") from exc
    data = ai_service.parse_json(c.text) or {}
    known = {s["ref"] for s in sources}
    cited = [x for x in (data.get("citations") or []) if isinstance(x, str) and x in known]
    answer = str(data.get("answer") or c.text or "")
    if not eff.retrieval.get("citations", True):
        import re
        answer, cited = re.sub(r"\[S\d{1,2}\]", "", answer).strip(), []
    p.audit(db, "rag.query", resource_type="tenant", resource_id=p.tenant_id, details={"sources": len(cited), "provider": chain.provider_name})
    db.commit()
    return {"answer": answer, "insufficient": bool(data.get("insufficient")), "citations": cited,
            "sources": [s for s in sources if s["ref"] in cited] if cited else sources, "provider": chain.provider_name, "model": c.model, **base}


@router.get("/rag/indexing/status")
def indexing_status(p: Principal = Depends(require("document:read")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    eff = rc.effective(db, p.tenant_id)
    st = knowledge_service.stats(db, p.tenant_id)
    live = db.scalar(select(func.count(Document.id)).where(Document.tenant_id == p.tenant_id, Document.deleted_at.is_(None))) or 0
    return {"engine": "rag" if eff is not None else "organisation", "live_documents": live,
            "pending_documents": max(0, live - st["indexed_documents"]), **st}
