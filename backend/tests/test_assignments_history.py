"""Assignments to a person or an AI (validation / review / information) and business vs technical history."""
from __future__ import annotations

import json

import httpx
from fastapi.testclient import TestClient

from app.ai import providers
from tests.conftest import PASSWORD, auth, login
from tests.test_access_victor import restricted_user, setup_types


def test_assign_to_human_and_ai_with_history(client: TestClient, two_tenants: dict) -> None:
    admin = two_tenants["token_a"]
    inv, hr, d_inv, d_hr = setup_types(client, admin)
    accountant = restricted_user(client, admin, inv)  # may read invoices only
    me = client.get("/api/v1/auth/me", headers=auth(accountant)).json()
    uid = (me.get("user") or me)["id"]

    # the assignee must be able to open the documents
    r = client.post("/api/v1/assignments", headers=auth(admin), json={
        "purpose": "validation", "target_ref": d_hr, "assignee_kind": "human", "assignee_user_id": uid})
    assert r.status_code == 422 and "accès" in r.text
    r = client.post("/api/v1/assignments", headers=auth(admin), json={
        "purpose": "validation", "target_ref": d_inv, "assignee_kind": "human", "assignee_user_id": uid, "instructions": "Vérifier le montant"})
    assert r.status_code == 201, r.text
    a = r.json()
    assert a["status"] == "open" and a["assignee"] == "Compta"
    inbox = client.get("/api/v1/assignments?box=inbox", headers=auth(accountant)).json()
    assert [x["id"] for x in inbox] == [a["id"]]
    assert client.post(f"/api/v1/assignments/{a['id']}/decision", headers=auth(accountant), json={"decision": "rejected"}).status_code == 422
    done = client.post(f"/api/v1/assignments/{a['id']}/decision", headers=auth(accountant), json={"decision": "approved", "comment": "OK"}).json()
    assert done["status"] == "done" and done["decision"] == "approved"
    assert client.post(f"/api/v1/assignments/{a['id']}/decision", headers=auth(admin), json={"decision": "approved"}).status_code == 403

    # AI review (Victor): an assessment, never a final decision
    client.post("/api/v1/ai/providers", headers=auth(admin), json={
        "name": "Local", "kind": "openai_compatible", "base_url": "http://llm.local/v1", "default_model": "local"})

    def llm(request: httpx.Request) -> httpx.Response:
        answer = {"summary": "Facture Atlas conforme", "findings": ["Montant présent"], "recommendation": "approve", "missing": []}
        return httpx.Response(200, json={"model": "local", "choices": [{"message": {"content": json.dumps(answer)}}],
                                         "usage": {"prompt_tokens": 50, "completion_tokens": 20}})
    providers.transport = httpx.MockTransport(llm)
    try:
        r = client.post("/api/v1/assignments", headers=auth(admin), json={
            "purpose": "validation", "target_ref": d_inv, "assignee_kind": "ai", "assignee_agent": "victor"})
        ai = r.json()
        assert r.status_code == 201 and ai["status"] == "done" and ai["decision"] == "recommended"
        assert ai["ai_result"]["recommendation"] == "approve" and ai["ai_result"]["summary"] == "Facture Atlas conforme"
    finally:
        providers.transport = None

    # presets
    pr = client.post("/api/v1/assignments/presets", headers=auth(admin), json={
        "name": "Revue IA des factures", "purpose": "review", "assignee_kind": "ai", "assignee_agent": "victor", "scope": "organisation"})
    assert pr.status_code == 201
    assert any(x["name"] == "Revue IA des factures" for x in client.get("/api/v1/assignments/presets", headers=auth(accountant)).json())
    assert client.post("/api/v1/assignments/presets", headers=auth(accountant), json={
        "name": "x", "purpose": "review", "assignee_kind": "ai", "scope": "organisation"}).status_code == 403

    # histories
    biz = client.get(f"/api/v1/documents/{d_inv}/history?kind=business", headers=auth(admin)).json()
    labels = [e["label"] for e in biz]
    assert "Document importé" in labels and "Réponse à une assignation" in labels and any(lbl.startswith("Assigné pour") for lbl in labels)
    tech = client.get(f"/api/v1/documents/{d_inv}/history?kind=technical", headers=auth(admin)).json()
    kinds = {e["kind"] for e in tech}
    assert {"job", "audit", "ai"} <= kinds
    assert any(e["kind"] == "job" and e["action"] == "text_extraction" for e in tech)
    # members without audit rights get only the business history
    assert client.get(f"/api/v1/documents/{d_inv}/history?kind=technical", headers=auth(accountant)).status_code == 404
    assert client.get(f"/api/v1/documents/{d_inv}/history", headers=auth(accountant)).status_code == 200
    # another organisation sees nothing
    assert client.get(f"/api/v1/documents/{d_inv}/history", headers=auth(two_tenants["token_b"])).status_code == 404
    _ = (PASSWORD, login)
