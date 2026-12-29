"""OpenRouter default gateway: keys, free-model scan, tier routing, fallbacks, key rotation, budgets, tenant choices."""
from __future__ import annotations

import json
import uuid
from collections.abc import Iterator

import httpx
import pytest
from fastapi.testclient import TestClient

from app.ai import providers
from app.database.session import session_scope
from app.services import ai_service
from app.services import openrouter_service as orr
from tests.conftest import auth

MODELS = {"data": [
    {"id": "meta-llama/llama-3.3-70b-instruct:free", "name": "Llama 3.3 70B (free)", "context_length": 131072,
     "pricing": {"prompt": "0", "completion": "0"}, "supported_parameters": ["response_format", "temperature"],
     "architecture": {"input_modalities": ["text"], "output_modalities": ["text"]}},
    {"id": "tiny/model:free", "name": "Tiny", "context_length": 4096, "pricing": {"prompt": "0", "completion": "0"}},
    {"id": "qwen/qwen3-32b:free", "name": "Qwen3 32B (free)", "context_length": 40960,
     "pricing": {"prompt": "0", "completion": "0"}, "supported_parameters": ["temperature"]},
    {"id": "some/image-model:free", "name": "Img", "context_length": 32000, "pricing": {"prompt": "0", "completion": "0"},
     "architecture": {"input_modalities": ["text"], "output_modalities": ["image"]}},
    {"id": "anthropic/claude-sonnet-4.5", "name": "Claude Sonnet", "context_length": 200000,
     "pricing": {"prompt": "0.000003", "completion": "0.000015"}},
]}


class FakeOpenRouter:
    def __init__(self) -> None:
        self.chats: list[dict] = []
        self.keys_seen: list[str] = []
        self.refuse_keys: set[str] = set()

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        key = request.headers.get("authorization", "").removeprefix("Bearer ")
        if path.endswith("/models"):
            return httpx.Response(200, json=MODELS)
        if path.endswith("/key"):
            if key in self.refuse_keys:
                return httpx.Response(401, json={"error": {"message": "invalid"}})
            return httpx.Response(200, json={"data": {"label": "k", "usage": 0, "limit": None, "is_free_tier": True,
                                                      "rate_limit": {"requests": 20, "interval": "10s"}}})
        if path.endswith("/chat/completions"):
            self.keys_seen.append(key)
            if key in self.refuse_keys:
                return httpx.Response(401, json={"error": {"message": "invalid key"}})
            body = json.loads(request.content)
            self.chats.append(body)
            answer = {"status": "ok", "summary": "ok", "key_points": [], "missing_information": []}
            return httpx.Response(200, json={"model": body["models"][0], "choices": [{"message": {"content": json.dumps(answer)}}],
                                             "usage": {"prompt_tokens": 120, "completion_tokens": 30}})
        return httpx.Response(404)


@pytest.fixture
def fake_or() -> Iterator[FakeOpenRouter]:
    from app.services import ai_router

    ai_router.store.reset()
    fake = FakeOpenRouter()
    providers.transport = httpx.MockTransport(fake)
    yield fake
    providers.transport = None
    ai_router.store.reset()


def test_pilot_keys_scan_and_tier_routing(client: TestClient, root_token: str, two_tenants: dict, fake_or: FakeOpenRouter) -> None:
    pilot = auth(root_token)
    # no key yet: organisations without a provider have no AI (nothing is faked)
    tid = uuid.UUID(two_tenants["a"]["id"])
    with session_scope(tenant_id=tid) as db:
        assert ai_service.active_provider(db, tid) is None

    assert client.post("/api/v1/platform/openrouter/keys", headers=pilot, json={"key": "not-a-key-but-long-enough"}).status_code == 422
    r = client.post("/api/v1/platform/openrouter/keys", headers=pilot, json={"key": "sk-or-v1-refused-0000000000", "label": "old"})
    assert r.status_code == 201 and r.json()["hint"] == "…0000"
    client.post("/api/v1/platform/openrouter/keys", headers=pilot, json={"key": "sk-or-v1-good-1111111111", "label": "main"})
    fake_or.refuse_keys.add("sk-or-v1-good-1111111111")  # newest key first: it is refused → rotation to the older one
    fake_or.refuse_keys.discard("sk-or-v1-refused-0000000000")

    out = client.post("/api/v1/platform/openrouter/refresh", headers=pilot).json()
    assert "sk-or" not in json.dumps(out)  # secrets never returned
    ids = [m["id"] for m in out["state"]["free_models"]]
    assert ids[0] == "meta-llama/llama-3.3-70b-instruct:free"
    assert "tiny/model:free" not in ids and "some/image-model:free" not in ids and "anthropic/claude-sonnet-4.5" not in ids
    statuses = {k["hint"]: k["status"]["ok"] for k in out["keys"]}
    assert statuses == {"…1111": False, "…0000": True}

    with session_scope(tenant_id=tid) as db:
        p = ai_service.active_provider(db, tid, feature="classification")
        assert p is not None and orr.is_managed(p) and p.name == orr.NAME_FREE
        res = ai_service.run_prompt(db, tid, prompt_code="document_summary", variables={"document_content": "Facture", "document_type": "Facture", "language": "fr"},
                                    feature="document_summary", idempotency_key="t1")
        assert res.data and res.data["status"] == "ok"
    chat = fake_or.chats[-1]
    assert chat["models"][0] == "meta-llama/llama-3.3-70b-instruct:free" and chat["models"][-1] == orr.FREE_ROUTER
    assert "response_format" not in chat and chat["max_tokens"] == 900  # summary cap (token optimisation)
    assert fake_or.keys_seen[-2:] == ["sk-or-v1-good-1111111111", "sk-or-v1-refused-0000000000"]  # rotated

    # paid model for interactive work, free for processing; budget exhausted → free tier
    client.put("/api/v1/platform/openrouter", headers=pilot, json={"paid_model": "anthropic/claude-sonnet-4.5", "paid_daily_tokens_per_tenant": 100})
    with session_scope(tenant_id=tid) as db:
        assert ai_service.active_provider(db, tid, feature="lina").name == orr.NAME_PAID
        assert ai_service.active_provider(db, tid, feature="metadata_extraction").name == orr.NAME_FREE
        ai_service.run_prompt(db, tid, prompt_code="document_summary", variables={"document_content": "x", "document_type": "x", "language": "fr"},
                              feature="victor", idempotency_key="t2")
    assert fake_or.chats[-1]["models"][0] == "anthropic/claude-sonnet-4.5"
    with session_scope(tenant_id=tid) as db:  # 150 tokens used > 100 budget
        assert ai_service.active_provider(db, tid, feature="lina").name == orr.NAME_FREE

    # the organisation's choices
    h = auth(two_tenants["token_a"])
    view = client.get("/api/v1/ai/openrouter", headers=h).json()
    assert view["in_use"] and view["usage"]["tiers"]["paid"]["requests"] >= 1
    r = client.put("/api/v1/ai/openrouter", headers=h, json={"preferred_free": ["qwen/qwen3-32b:free"], "interactive_tier": "free"})
    assert r.json()["active_free"][0] == "qwen/qwen3-32b:free"
    with session_scope(tenant_id=tid) as db:
        assert ai_service.active_provider(db, tid, feature="lina").name == orr.NAME_FREE
    client.put("/api/v1/ai/openrouter", headers=h, json={"use_platform": False})
    with session_scope(tenant_id=tid) as db:
        assert ai_service.active_provider(db, tid, feature="lina") is None
    # the other organisation is unaffected by tenant A's opt-out
    tb = uuid.UUID(two_tenants["b"]["id"])
    with session_scope(tenant_id=tb) as db:
        assert ai_service.active_provider(db, tb, feature="lina") is not None
    # members cannot change the Pilot settings
    assert client.put("/api/v1/platform/openrouter", headers=h, json={"enabled": False}).status_code in (401, 403)


def test_prompt_fits_the_context_window() -> None:
    system, user, cut = orr.fit("S" * 100, "A" * 5000 + "QUESTION", 2000)
    assert cut and user.endswith("QUESTION") and len(system) + len(user) < 2200
    assert orr.fit("s", "short", 2000) == ("s", "short", False)


def test_pilot_replaces_a_key_in_place(client: TestClient, root_token: str, fake_or) -> None:
    pilot = auth(root_token)
    first = client.post("/api/v1/platform/openrouter/keys", headers=pilot, json={"key": "sk-or-v1-first-aaaaaaaaaaaa1111", "label": "Démo"}).json()
    client.post("/api/v1/platform/openrouter/keys", headers=pilot, json={"key": "sk-or-v1-second-bbbbbbbbbbb2222"})
    assert client.post("/api/v1/platform/openrouter/keys", headers=pilot, json={"key": "sk-orca-not-an-openrouter-key-1234"}).status_code == 422
    bad = client.put(f"/api/v1/platform/openrouter/keys/{first['id']}", headers=pilot, json={"key": "sk-orca-not-an-openrouter-key-1234"})
    assert bad.status_code == 422 and "sk-or-" in bad.text
    out = client.put(f"/api/v1/platform/openrouter/keys/{first['id']}", headers=pilot, json={"key": "sk-or-v1-rotated-cccccccccc3333", "label": "Production"}).json()
    assert out == {"id": first["id"], "hint": "…3333", "label": "Production"}
    keys = [k for k in client.get("/api/v1/platform/openrouter", headers=pilot).json()["keys"] if k["source"] == "pilot"]
    assert [k["hint"] for k in keys][-2:] in (["…2222", "…3333"], ["…3333", "…2222"]) and keys[[k["id"] for k in keys].index(first["id"])]["label"] == "Production"
    assert client.put("/api/v1/platform/openrouter/keys/unknown", headers=pilot, json={"label": "x"}).status_code == 404
