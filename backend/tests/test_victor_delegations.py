"""Delegations to Victor: rules per member / organisation, triggers, auto-confirmation of safe actions, history."""
from __future__ import annotations

from fastapi.testclient import TestClient

from tests.conftest import auth
from tests.test_access_victor import Planner, planner, restricted_user, setup_types  # noqa: F401


def test_delegation_on_document_received_and_history(client: TestClient, two_tenants: dict, planner: Planner) -> None:  # noqa: F811
    admin = two_tenants["token_a"]
    client.post("/api/v1/ai/providers", headers=auth(admin), json={
        "name": "Local", "kind": "openai_compatible", "base_url": "http://llm.local/v1", "default_model": "local"})
    r = client.post("/api/v1/victor/delegations", headers=auth(admin), json={
        "name": "Tag des factures", "trigger": "document_received", "instruction": "Ajoute le tag « à-revoir » au document reçu",
        "mode": "auto", "scope": "organisation"})
    assert r.status_code == 201, r.text
    rule = r.json()

    import json as _json

    import httpx

    from app.ai import providers

    def handler(request: httpx.Request) -> httpx.Response:
        prompt = _json.loads(request.content)["messages"][1]["content"]
        if "Règles d'orchestration" not in prompt:  # the pipeline's own AI steps: nothing confident
            step: dict = {"document_type": None, "confidence": 0.1}
        elif "[add_tags]" in prompt:
            step = {"tool": None, "message": "Tag ajouté."}
        else:
            doc_id = prompt.split("document id = ")[1].split()[0]
            step = {"tool": "add_tags", "args": {"document_ids": [doc_id], "tags": ["a-revoir"]}, "message": ""}
        return httpx.Response(200, json={"model": "local", "choices": [{"message": {"content": _json.dumps(step)}}],
                                         "usage": {"prompt_tokens": 10, "completion_tokens": 5}})
    providers.transport = httpx.MockTransport(handler)

    doc = client.post("/api/v1/documents", headers=auth(admin), files={"file": ("f.txt", b"Facture Atlas 42", "text/plain")}).json()["id"]
    d = client.get(f"/api/v1/documents/{doc}", headers=auth(admin)).json()
    assert "a-revoir" in d["tags"]  # auto mode: safe action applied without confirmation

    hist = client.get("/api/v1/victor/history", headers=auth(admin)).json()
    run = next(h for h in hist if h["origin"] == "delegation")
    assert run["delegation"] == "Tag des factures" and run["trigger"] == "document_received" and run["status"] == "done"
    assert run["pending"][0]["status"] == "done"
    lst = client.get("/api/v1/victor/delegations", headers=auth(admin)).json()
    assert lst["delegations"][0]["runs"] == 1 and lst["can_organisation"] is True

    # a member cannot create organisation rules, nor see the admin's rules
    inv = {t["code"]: t for t in client.get("/api/v1/document-types", headers=auth(admin)).json()}["invoice"]
    user = restricted_user(client, admin, inv)
    assert client.post("/api/v1/victor/delegations", headers=auth(user), json={
        "trigger": "daily", "instruction": "Résume les documents d'hier", "scope": "organisation"}).status_code == 403
    assert client.get("/api/v1/victor/delegations", headers=auth(user)).json()["delegations"] == []
    mine = client.post("/api/v1/victor/delegations", headers=auth(user), json={"trigger": "daily", "instruction": "Résume les documents d'hier"})
    assert mine.status_code == 201 and mine.json()["mode"] == "propose"
    assert client.get("/api/v1/victor/history?scope=all", headers=auth(user)).json() == []  # downgraded to « me »
    assert client.delete(f"/api/v1/victor/delegations/{rule['id']}", headers=auth(user)).status_code == 404
