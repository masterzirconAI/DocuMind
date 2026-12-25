"""Victor everywhere: launched with a context, extended tools within the profile, actions only after confirmation."""
from __future__ import annotations

from fastapi.testclient import TestClient

from tests.conftest import auth
from tests.test_access_victor import Planner, planner, restricted_user, setup_types  # noqa: F401


def test_context_tools_and_confirmed_actions(client: TestClient, two_tenants: dict, planner: Planner) -> None:  # noqa: F811
    admin = two_tenants["token_a"]
    inv, hr, d_inv, d_hr = setup_types(client, admin)
    client.post("/api/v1/ai/providers", headers=auth(admin), json={
        "name": "Local", "kind": "openai_compatible", "base_url": "http://llm.local/v1", "default_model": "local"})

    planner.script = [
        {"tool": "get_document", "args": {"document_id": d_inv}, "message": ""},
        {"tool": "add_tags", "args": {"document_ids": [d_inv], "tags": ["urgent"]}, "message": ""},
        {"tool": None, "message": "Je propose d'ajouter le tag « urgent »."},
    ]
    r = client.post("/api/v1/victor/ask", headers=auth(admin), json={
        "message": "Marque ce document comme urgent",
        "context": {"module": "Documents", "label": "Facture Atlas", "entity_type": "document", "entity_id": d_inv}})
    assert r.status_code == 200, r.text
    msg = r.json()["message"]
    prompt = planner.prompts[0]
    assert "Élément sélectionné : Facture Atlas" in prompt and d_inv in prompt
    assert "Règles d'orchestration" in prompt and "add_tags" in prompt and "[ACTION À CONFIRMER]" in prompt
    assert msg["meta"]["actions"][0]["tool"] == "get_document" and msg["meta"]["actions"][0]["result"]["title"]
    pending = msg["meta"]["pending_actions"]
    assert len(pending) == 1 and pending[0]["tool"] == "add_tags" and pending[0]["status"] == "pending"
    # not applied before confirmation
    assert "urgent" not in client.get(f"/api/v1/documents/{d_inv}", headers=auth(admin)).json()["tags"]
    url = f"/api/v1/victor/messages/{msg['id']}/actions/{pending[0]['id']}"
    done = client.post(url, headers=auth(admin), json={"approve": True}).json()
    assert done["status"] == "done"
    assert "urgent" in client.get(f"/api/v1/documents/{d_inv}", headers=auth(admin)).json()["tags"]
    assert client.post(url, headers=auth(admin), json={"approve": True}).status_code == 422  # no replay

    # a read-only profile: no action tools offered, and an attempt is refused
    user = restricted_user(client, admin, inv)
    planner.script = [
        {"tool": "add_tags", "args": {"document_ids": [d_inv], "tags": ["x"]}, "message": ""},
        {"tool": "get_document", "args": {"document_id": d_hr}, "message": ""},
        {"tool": None, "message": "Je ne peux pas modifier ce document."},
    ]
    r = client.post("/api/v1/victor/ask", headers=auth(user), json={"message": "Tague ce document"}).json()
    assert "add_tags" not in planner.prompts[-1].split("Outils disponibles")[1].split("Contexte")[0]
    acts = r["message"]["meta"]["actions"]
    assert "non autorisé" in acts[0]["error"]
    assert "périmètre" in acts[1]["error"]  # HR document out of the accountant's scope
    assert r["message"]["meta"]["pending_actions"] == []
    # another user cannot confirm someone else's action
    assert client.post(url, headers=auth(user), json={"approve": True}).status_code == 404
