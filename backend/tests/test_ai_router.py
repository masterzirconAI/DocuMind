"""AI router: catalogue filled by the scan, paid models for all organisations with prices, health and cooldowns,
profile-aware chains, long-document routing, and token optimisation (compaction, answer caps, cache)."""
from __future__ import annotations

import json
import uuid
from collections.abc import Iterator

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.ai import providers
from app.database.session import session_scope
from app.models import AIModelPrice
from app.models.ai import AIUsageEvent
from app.services import ai_router, ai_service
from app.services import openrouter_service as orr
from tests.conftest import auth

MODELS = {"data": [
    {"id": "big/free-json:free", "name": "Big JSON", "context_length": 131072, "pricing": {"prompt": "0", "completion": "0"},
     "supported_parameters": ["response_format"], "architecture": {"input_modalities": ["text"], "output_modalities": ["text"]}},
    {"id": "small/free:free", "name": "Small", "context_length": 16000, "pricing": {"prompt": "0", "completion": "0"}},
    {"id": "mid/free:free", "name": "Mid", "context_length": 64000, "pricing": {"prompt": "0", "completion": "0"}},
    {"id": "vendor/paid-long", "name": "Paid Long", "context_length": 1_000_000, "top_provider": {"max_completion_tokens": 32000},
     "pricing": {"prompt": "0.000002", "completion": "0.00001"}, "supported_parameters": ["tools", "response_format"]},
    {"id": "vendor/paid-cheap", "name": "Paid Cheap", "context_length": 128000, "pricing": {"prompt": "0.0000002", "completion": "0.0000008"}},
]}


class Fake:
    def __init__(self) -> None:
        self.chats: list[dict] = []
        self.fail_models: dict[str, int] = {}

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/models"):
            return httpx.Response(200, json=MODELS)
        if path.endswith("/key"):
            return httpx.Response(200, json={"data": {"usage": 0, "limit": None, "is_free_tier": True}})
        body = json.loads(request.content)
        self.chats.append(body)
        first = body["models"][0]
        if first in self.fail_models:
            return httpx.Response(self.fail_models[first], json={"error": {"message": "rate limited"}})
        answer = {"status": "ok", "summary": "ok", "key_points": [], "missing_information": []}
        return httpx.Response(200, json={"model": first, "choices": [{"message": {"content": json.dumps(answer)}}],
                                         "usage": {"prompt_tokens": 200, "completion_tokens": 40}})


@pytest.fixture
def fake() -> Iterator[Fake]:
    ai_router.store.reset()
    f = Fake()
    providers.transport = httpx.MockTransport(f)
    yield f
    providers.transport = None
    ai_router.store.reset()


def _setup(client: TestClient, root_token: str) -> dict:
    pilot = auth(root_token)
    client.post("/api/v1/platform/openrouter/keys", headers=pilot, json={"key": "sk-or-v1-router-2222222222"})
    client.post("/api/v1/platform/openrouter/refresh", headers=pilot)
    return pilot


def _summary(db, tid: uuid.UUID, key: str, content: str = "Facture") -> ai_service.AIResult:
    return ai_service.run_prompt(db, tid, prompt_code="document_summary", feature="document_summary", idempotency_key=key,
                                 variables={"document_content": content, "document_type": "Facture", "language": "fr"})


def test_catalogue_paid_models_and_prices(client: TestClient, root_token: str, two_tenants: dict, fake: Fake) -> None:
    pilot = _setup(client, root_token)
    cat = client.get("/api/v1/platform/openrouter/catalog?tier=paid", headers=pilot).json()
    assert [m["id"] for m in cat["models"]] == ["vendor/paid-cheap", "vendor/paid-long"]  # cheapest first
    long = cat["models"][1]
    assert long["input_per_mtok"] == 2.0 and long["output_per_mtok"] == 10.0 and long["context_length"] == 1_000_000 and long["tools"]
    assert client.get("/api/v1/platform/openrouter/catalog?tier=free&q=json", headers=pilot).json()["total"] == 1

    bad = client.put("/api/v1/platform/openrouter", headers=pilot, json={"paid_models": [{"id": "nope/unknown"}]})
    assert bad.status_code == 422
    assert client.put("/api/v1/platform/openrouter", headers=pilot, json={"paid_models": [{"id": "small/free:free"}]}).status_code == 422
    out = client.put("/api/v1/platform/openrouter", headers=pilot, json={"paid_models": [
        {"id": "vendor/paid-long", "roles": ["interactive", "long_context"], "priority": 1, "max_output": 4000},
        {"id": "vendor/paid-cheap", "roles": ["processing"], "priority": 2},
    ]}).json()
    assert out["paid_model"] == "vendor/paid-long"  # older clients still see the first assistant model
    assert out["paid_models_view"][0]["catalog"]["input_per_mtok"] == 2.0
    with session_scope(bypass_rls=True) as db:
        prices = {p.model: (float(p.input_per_mtok), float(p.output_per_mtok)) for p in db.scalars(select(AIModelPrice))}
    assert prices["vendor/paid-long"] == (2.0, 10.0) and prices["vendor/paid-cheap"] == (0.2, 0.8)
    # the tenant sees the list, and the assistants go to the paid model with its own answer cap
    tid = uuid.UUID(two_tenants["a"]["id"])
    view = client.get("/api/v1/ai/openrouter", headers=auth(two_tenants["token_a"])).json()
    assert [m["id"] for m in view["paid_models"]] == ["vendor/paid-long", "vendor/paid-cheap"]
    with session_scope(tenant_id=tid) as db:
        ai_service.run_prompt(db, tid, prompt_code="document_summary", feature="victor", idempotency_key="v1",
                              variables={"document_content": "x", "document_type": "x", "language": "fr"})
        ev = db.scalars(select(AIUsageEvent).where(AIUsageEvent.idempotency_key.like("v1:%"))).one()
        assert ev.model == "vendor/paid-long" and ev.estimated_cost is not None  # priced from the catalogue
    assert fake.chats[-1]["models"][0] == "vendor/paid-long" and fake.chats[-1]["max_tokens"] == 4000
    # processing: free chain first, the paid « processing » model as the last resort
    with session_scope(tenant_id=tid) as db:
        _summary(db, tid, "p1", "Contrat de bail")
    chain = fake.chats[-1]["models"]
    assert chain[0].endswith(":free") and chain[-1] == "vendor/paid-cheap" and orr.FREE_ROUTER in chain


def test_health_cooldown_and_reroute(client: TestClient, root_token: str, two_tenants: dict, fake: Fake) -> None:
    _setup(client, root_token)
    tid = uuid.UUID(two_tenants["a"]["id"])
    with session_scope(tenant_id=tid) as db:
        first = orr.free_models(db, tid, "extract")[0]
        assert first == "big/free-json:free"  # JSON-capable model leads the extraction profile
        fake.fail_models[first] = 429
        res = _summary(db, tid, "h1", "Bon de commande")
        assert res.data["status"] == "ok"
    assert ai_router.cooling(first)  # rate-limited → cooldown
    assert fake.chats[-2]["models"][0] == first and fake.chats[-1]["models"][0] != first  # re-routed at once
    assert ai_router.health(fake.chats[-1]["models"][0])["ok"] == 1
    with session_scope(tenant_id=tid) as db:
        assert orr.free_models(db, tid, "extract")[0] != first  # skipped while cooling
    pilot = auth(root_token)
    view = client.get("/api/v1/platform/openrouter", headers=pilot).json()
    row = next(h for h in view["health"] if h["id"] == first)
    assert row["cooling"] and row["fail"] >= 1 and "rate" in row["last_error"]
    assert view["savings"]["rerouted"] >= 1


def test_long_document_goes_to_a_large_window(client: TestClient, root_token: str, two_tenants: dict, fake: Fake) -> None:
    pilot = _setup(client, root_token)
    tid = uuid.UUID(two_tenants["a"]["id"])
    with session_scope(tenant_id=tid) as db:
        assert orr.free_models(db, tid, "long", need_tokens=50_000)[0] == "big/free-json:free"  # small windows dropped
        assert "small/free:free" not in orr.free_models(db, tid, "long", need_tokens=50_000)[:2]
    client.put("/api/v1/platform/openrouter", headers=pilot, json={"paid_models": [
        {"id": "vendor/paid-long", "roles": ["long_context"], "priority": 1}], "paid_daily_tokens_per_tenant": 10_000_000})
    huge = "Ligne de contrat numéro unique " * 25_000  # ≈ 220k tokens: larger than every free window
    with session_scope(tenant_id=tid) as db:
        _summary(db, tid, "long1", "".join(f"{huge[:5000]} {i}\n" for i in range(160)))
    assert fake.chats[-1]["models"][0] == "vendor/paid-long"
    assert ai_router.savings(1)["truncation_avoided"] >= 1


def test_token_optimisation_compaction_and_cache(client: TestClient, root_token: str, two_tenants: dict, fake: Fake) -> None:
    pages = "".join(f"[[page {n}]]\nSOCIETE DUPONT - Confidentiel\nLigne {n} du contrat.....................12\n\n\n\nPage {n} / 5\n" for n in range(1, 6))
    compacted, saved = ai_router.compact(pages)
    assert "SOCIETE DUPONT" not in compacted and "Page 3 / 5" not in compacted and "Ligne 3 du contrat...12" in compacted
    assert saved > 100

    _setup(client, root_token)
    tid = uuid.UUID(two_tenants["a"]["id"])
    with session_scope(tenant_id=tid) as db:
        _summary(db, tid, "c1", pages)
        n = len(fake.chats)
        res = _summary(db, tid, "c2", pages)  # same prompt, same text → cached answer, no call
        assert res.data["status"] == "ok" and res.credits == 0 and len(fake.chats) == n
        ev = db.scalars(select(AIUsageEvent).where(AIUsageEvent.idempotency_key == "c2:cache")).one()
        assert ev.status == "cached" and ev.input_tokens == 0
    assert "SOCIETE DUPONT" not in fake.chats[-1]["messages"][1]["content"]  # compacted before sending
    # another organisation never reads tenant A's cache
    tb = uuid.UUID(two_tenants["b"]["id"])
    with session_scope(tenant_id=tb) as db:
        _summary(db, tb, "c3", pages)
    assert len(fake.chats) == n + 1
    s = ai_router.savings(1)
    assert s["cache_hits"] == 1 and s["cache_tokens"] == 240 and s["compact_tokens"] > 0
    # the Pilot can switch the cache off
    client.put("/api/v1/platform/openrouter", headers=auth(root_token), json={"optimize": {"compact": True, "cache": False, "cache_ttl_hours": 24}})
    with session_scope(tenant_id=tid) as db:
        _summary(db, tid, "c4", pages)
    assert len(fake.chats) == n + 2
