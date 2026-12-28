"""Licence basket (catalogue with explanations, admin basket straight to the Pilot, member basket via the admin,
Pilot grants a whole basket), intelligent support agent (answer, choices, resolution, hand-over), and the free
AI providers of the platform (key check, model choice, routing and fallback without OpenRouter)."""
from __future__ import annotations

import json
import uuid
from collections.abc import Iterator

import httpx
import pytest
from fastapi.testclient import TestClient

from app.ai import providers
from app.database.session import session_scope
from app.services import ai_router, ai_service
from app.services import free_pool_service as pool
from tests.conftest import auth
from tests.test_licensing_support import member


def test_licence_basket(client: TestClient, root_token: str, two_tenants: dict) -> None:
    root, admin, tid = auth(root_token), two_tenants["token_a"], two_tenants["a"]["id"]
    client.put(f"/api/v1/platform/tenants/{tid}/modules", headers=root, json={"modules": {"projects": False, "sso": False}})
    client.put("/api/v1/platform/prices/projects", headers=root, json={"billing_mode": "per_user", "unit_price_cents": 12_000})
    client.put("/api/v1/platform/prices/sso", headers=root, json={"billing_mode": "per_tenant", "unit_price_cents": 90_000,
                                                                     "description": "Connexion avec vos comptes Microsoft."})
    client.put("/api/v1/platform/prices/users", headers=root, json={"billing_mode": "per_user", "unit_price_cents": 5_000})
    cat = client.get("/api/v1/licences/catalogue", headers=auth(admin)).json()
    by = {c["module"]: c for c in cat}
    assert by["projects"]["explanation"].startswith("Gestion de projet") and by["projects"]["group"] == "Métier"
    assert by["sso"]["explanation"] == "Connexion avec vos comptes Microsoft."  # the Pilot's text wins
    assert cat[0]["module"] == "users"  # « Utilisateurs » first

    # the administrator's basket goes straight to the Pilot
    r = client.post("/api/v1/licences/cart", headers=auth(admin), json={"items": [
        {"module": "projects", "quantity": 3}, {"module": "sso", "quantity": 9}, {"module": "users", "quantity": 2}], "comment": "Démarrage"})
    assert r.status_code == 201, r.text
    cart = r.json()
    assert cart["status"] == "pending_pilot" and cart["totals_cents"] == {"EUR": 36_000 + 90_000 + 10_000}
    assert {i["module"]: i["quantity"] for i in cart["items"]} == {"projects": 3, "sso": 1, "users": 2}
    assert client.get("/api/v1/licences/catalogue", headers=auth(admin)).json()[1]["pending"] in (True, False)
    assert client.post("/api/v1/licences/cart", headers=auth(admin), json={"items": [{"module": "nope"}]}).status_code == 422

    # a member's basket waits for the administrator, who validates it as a whole
    user = member(client, admin, "ines@acme.example.com")
    mine = client.post("/api/v1/licences/cart", headers=auth(user), json={"items": [{"module": "users", "quantity": 1}]}).json()
    assert mine["status"] == "pending_admin"
    assert client.post(f"/api/v1/licences/carts/{mine['cart_id']}/admin-decision", headers=auth(user), json={"approve": True}).status_code == 403
    ok = client.post(f"/api/v1/licences/carts/{mine['cart_id']}/admin-decision", headers=auth(admin), json={"approve": True}).json()
    assert ok[0]["status"] == "pending_pilot"
    assert client.post(f"/api/v1/licences/carts/{mine['cart_id']}/cancel", headers=auth(user)).json() == {"cancelled": 1}

    # the Pilot grants the whole basket: modules on, seats added, one billing line per module
    out = client.post(f"/api/v1/platform/licence-carts/{cart['cart_id']}/decision", headers=root, json={"approve": True}).json()
    assert {x["status"] for x in out} == {"approved"}
    feats = client.get("/api/v1/tenant/features", headers=auth(admin)).json()["modules"]
    assert feats["projects"] is True and feats["sso"] is True
    assert client.get("/api/v1/licences/billing", headers=auth(admin)).json()["annual_total_cents"] == 136_000
    again = client.post("/api/v1/licences/cart", headers=auth(admin), json={"items": [{"module": "sso"}]})
    assert again.status_code == 422 and "Déjà actif" in again.text
    assert client.post(f"/api/v1/platform/licence-carts/{cart['cart_id']}/decision", headers=root, json={"approve": True}).status_code == 409


class FakeAI:
    """OpenAI-compatible fake for the free providers (Groq refuses one key, answers support questions)."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []
        self.fail_hosts: set[str] = set()
        self.agent_answer = {"answer": "Vérifiez le filtre « Extraits ».", "recommendations": ["Ouvrez la liste des documents"],
                             "choices": ["Ça ne marche toujours pas"], "needs_human": False}

    def __call__(self, request: httpx.Request) -> httpx.Response:
        host, path = request.url.host, request.url.path
        key = request.headers.get("authorization", "").removeprefix("Bearer ")
        if path.endswith("/models"):
            if key == "bad-key-0000000000":
                return httpx.Response(401, json={"error": "invalid"})
            if "groq" in host:
                return httpx.Response(200, json={"data": [{"id": "llama-3.3-70b-versatile"}, {"id": "whisper-large-v3"}, {"id": "openai/gpt-oss-120b"}]})
            if "googleapis" in host:
                return httpx.Response(200, json={"data": [{"id": "models/gemini-2.5-flash"}, {"id": "models/text-embedding-004"}]})
            return httpx.Response(200, json={"data": [{"id": "gpt-oss-120b"}]})
        body = json.loads(request.content)
        self.calls.append((host, body))
        if host in self.fail_hosts:
            return httpx.Response(429, json={"error": {"message": "rate limit"}})
        content = self.agent_answer if "agent support" in body["messages"][0]["content"] else \
            {"status": "ok", "summary": "ok", "key_points": [], "missing_information": []}
        return httpx.Response(200, json={"model": body["model"], "choices": [{"message": {"content": json.dumps(content)}}],
                                         "usage": {"prompt_tokens": 50, "completion_tokens": 20}})


@pytest.fixture
def fake_ai() -> Iterator[FakeAI]:
    ai_router.store.reset()
    f = FakeAI()
    providers.transport = httpx.MockTransport(f)
    yield f
    providers.transport = None
    ai_router.store.reset()


def test_free_providers_without_openrouter(client: TestClient, root_token: str, two_tenants: dict, fake_ai: FakeAI) -> None:
    root, tid = auth(root_token), uuid.UUID(two_tenants["a"]["id"])
    view = client.get("/api/v1/platform/openrouter", headers=root).json()["free_pool"]
    assert [p["code"] for p in view["providers"]] == ["groq", "gemini", "cerebras", "mistral", "github"] and not view["usable"]
    with session_scope(tenant_id=tid) as db:
        assert ai_service.active_provider(db, tid, feature="classification") is None  # nothing faked without a key
    v = client.put("/api/v1/platform/ai-pool/groq", headers=root, json={"key": "gsk_test_groq_1234567890"}).json()
    groq = next(p for p in v["providers"] if p["code"] == "groq")
    assert groq["ok"] and groq["models"][:2] == ["llama-3.3-70b-versatile", "openai/gpt-oss-120b"] and groq["hint"] == "…7890"
    assert "gsk_" not in json.dumps(v)
    bad = client.put("/api/v1/platform/ai-pool/cerebras", headers=root, json={"key": "bad-key-0000000000"}).json()
    assert next(p for p in bad["providers"] if p["code"] == "cerebras")["ok"] is False
    client.put("/api/v1/platform/ai-pool/gemini", headers=root, json={"key": "AIza-test-gemini-123456"})
    assert client.get("/api/v1/platform/openrouter", headers=root).json()["free_pool"]["usable"] == ["groq", "gemini"]

    with session_scope(tenant_id=tid) as db:
        p = ai_service.active_provider(db, tid, feature="classification")
        assert p is not None and p.name.startswith("Plateforme · Groq") and p.api_key_encrypted is None
        assert ai_service.own_provider(db, tid) is None  # platform rows are never the organisation's own
        res = ai_service.run_prompt(db, tid, prompt_code="document_summary", feature="document_summary", idempotency_key="fp1",
                                    variables={"document_content": "Facture", "document_type": "Facture", "language": "fr"})
        assert res.data["status"] == "ok" and res.provider.id == p.id
    assert fake_ai.calls[-1][0] == "api.groq.com" and fake_ai.calls[-1][1]["model"] == "llama-3.3-70b-versatile"
    # Groq saturated → Gemini answers (automatic fallback), Groq's model goes into cooldown
    fake_ai.fail_hosts.add("api.groq.com")
    with session_scope(tenant_id=tid) as db:
        res = ai_service.run_prompt(db, tid, prompt_code="document_summary", feature="document_summary", idempotency_key="fp2",
                                    variables={"document_content": "Contrat", "document_type": "Contrat", "language": "fr"})
        assert res.provider.name.startswith("Plateforme · Google Gemini")
    assert fake_ai.calls[-1][0] == "generativelanguage.googleapis.com" and fake_ai.calls[-1][1]["model"] == "gemini-2.5-flash"
    assert ai_router.cooling("llama-3.3-70b-versatile")
    with session_scope(tenant_id=tid) as db:  # while Groq cools down, Gemini leads
        assert pool.ensure(db, tid)[0].name.startswith("Plateforme · Google Gemini")
    # the organisation sees which free providers serve it
    tview = client.get("/api/v1/ai/openrouter", headers=auth(two_tenants["token_a"])).json()
    assert tview["in_use"] and [p["code"] for p in tview["free_providers"]] == ["groq", "gemini"]
    # the Pilot can remove a key
    v = client.put("/api/v1/platform/ai-pool/groq", headers=root, json={"remove_key": True}).json()
    assert v["usable"] == ["gemini"]


def test_support_agent(client: TestClient, root_token: str, two_tenants: dict, fake_ai: FakeAI) -> None:
    root, admin = auth(root_token), two_tenants["token_a"]
    client.put("/api/v1/platform/ai-pool/groq", headers=root, json={"key": "gsk_test_groq_1234567890"})
    user = member(client, admin, "zoe@acme.example.com")
    t = client.post("/api/v1/support/tickets", headers=auth(user), json={
        "module": "documents", "title": "Document verrouillé", "description": "Je ne peux pas modifier un contrat."}).json()
    assert t["handled_by"] == "agent"
    d = client.get(f"/api/v1/support/tickets/{t['id']}", headers=auth(user)).json()
    agent = d["messages"][-1]
    assert agent["author_kind"] == "agent" and "Extraits" in agent["body"] and agent["recommendations"]
    assert [c["kind"] for c in agent["choices"]] == ["reply", "resolved", "human"] and d["status"] == "waiting"
    # the user clicks a suggested follow-up: the agent answers again
    d = client.post(f"/api/v1/support/tickets/{t['id']}/choice", headers=auth(user), json={"choice_id": "r0"}).json()
    d = client.get(f"/api/v1/support/tickets/{t['id']}", headers=auth(user)).json()
    assert [m["author_kind"] for m in d["messages"]] == ["agent", "user", "agent"] and d["agent_turns"] == 2
    assert d["messages"][0]["choices"] == []  # only the last answer keeps its buttons
    # resolved by the agent: closed, never reaches the human queue
    d = client.post(f"/api/v1/support/tickets/{t['id']}/choice", headers=auth(user), json={"choice_id": "resolved"}).json()
    assert d["status"] == "closed" and d["handled_by"] == "agent"
    assert client.get("/api/v1/platform/support/tickets", headers=root, params={"handled_by": "human"}).json()["items"] == []

    # another ticket: the user asks for a person → human queue
    t2 = client.post("/api/v1/support/tickets", headers=auth(user), json={
        "module": "factures", "title": "Facture en double", "description": "Deux factures pour le même mois."}).json()
    d = client.post(f"/api/v1/support/tickets/{t2['id']}/choice", headers=auth(user), json={"choice_id": "human"}).json()
    assert d["handled_by"] == "human" and d["messages"][-1]["author_kind"] == "system"
    q = client.get("/api/v1/platform/support/tickets", headers=root, params={"handled_by": "human"}).json()
    assert [i["number"] for i in q["items"]] == [t2["number"]] and q["counts"]["open_human"] == 1

    # the agent itself asks for a person
    fake_ai.agent_answer = {**fake_ai.agent_answer, "needs_human": True}
    t3 = client.post("/api/v1/support/tickets", headers=auth(user), json={
        "module": "sécurité", "title": "Accès suspect", "description": "Connexion inconnue sur mon compte."}).json()
    assert client.get(f"/api/v1/support/tickets/{t3['id']}", headers=auth(user)).json()["handled_by"] == "human"

    # no AI at all → straight to a person, with an honest message
    client.put("/api/v1/platform/ai-pool/groq", headers=root, json={"remove_key": True})
    t4 = client.post("/api/v1/support/tickets", headers=auth(user), json={
        "module": "documents", "title": "Question", "description": "Comment restaurer un document ?"}).json()
    d = client.get(f"/api/v1/support/tickets/{t4['id']}", headers=auth(user)).json()
    assert d["handled_by"] == "human" and "n'est pas disponible" in d["messages"][-1]["body"]
