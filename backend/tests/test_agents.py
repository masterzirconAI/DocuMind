"""AI workforce: catalogue, tools within the user's rights, confirmations, sources, quotas, administration."""
from __future__ import annotations

from fastapi.testclient import TestClient

from tests.conftest import PASSWORD, auth, login
from tests.test_access_victor import Planner, planner  # noqa: F401 — fixture
from tests.test_projects import enable_projects


def _provider(client: TestClient, token: str) -> None:
    r = client.post("/api/v1/ai/providers", headers=auth(token), json={
        "name": "Local", "kind": "openai_compatible", "base_url": "http://llm.local/v1", "default_model": "local"})
    assert r.status_code in (200, 201), r.text


def _agents(client: TestClient, token: str) -> dict[str, dict]:
    return {a["code"]: a for a in client.get("/api/v1/agents", headers=auth(token)).json()}


def test_catalogue_and_project_manager_proposes_actions_for_confirmation(
        client: TestClient, two_tenants: dict, root_token: str, planner: Planner) -> None:  # noqa: F811
    admin = two_tenants["token_a"]
    agents = _agents(client, admin)
    assert {"lina", "project_manager", "scrum_master", "pmo", "solution_architect", "tech_lead", "business_analyst",
            "qa_engineer", "document_expert"} <= set(agents)
    pm = agents["project_manager"]
    assert pm["is_system"] and any(t["name"] == "create_task" and t["mutating"] for t in pm["tools"])
    assert "system_prompt" in pm  # administrators see the configuration

    assert client.post(f"/api/v1/agents/{pm['id']}/ask", headers=auth(admin), json={"message": "état ?"}).status_code == 409
    _provider(client, admin)
    enable_projects(client, root_token, two_tenants["a"])
    proj = client.post("/api/v1/projects", headers=auth(admin), json={"code": "CRM", "name": "Nouveau CRM"}).json()

    planner.script = [
        {"tool": "project_analysis", "args": {"project": "CRM"}, "message": ""},
        {"tool": "create_task", "args": {"project": "CRM", "title": "Rédiger le plan de recette", "kind": "task", "priority": 2}, "message": ""},
        {"tool": "delete_everything", "args": {}, "message": ""},
        {"tool": None, "message": "Le projet est sain. Je propose d'ajouter la tâche de recette."},
    ]
    r = client.post(f"/api/v1/agents/{pm['id']}/ask", headers=auth(admin), json={"message": "Analyse le projet CRM"})
    assert r.status_code == 200, r.text
    msg = r.json()["message"]
    assert msg["meta"]["actions"][0]["tool"] == "project_analysis"
    assert msg["meta"]["actions"][0]["result"]["project"]["code"] == "CRM"
    assert msg["meta"]["actions"][1]["error"] == "outil non autorisé"
    pending = msg["meta"]["pending_actions"]
    assert [p["tool"] for p in pending] == ["create_task"] and pending[0]["status"] == "pending"
    # Nothing was created yet.
    assert client.get(f"/api/v1/projects/{proj['id']}/tasks", headers=auth(admin)).json() == []
    # Only the agent's own tools are offered to the model.
    assert "project_analysis(" in planner.prompts[0] and "read_document(" not in planner.prompts[0]

    url = f"/api/v1/agents/{pm['id']}/messages/{msg['id']}/actions/{pending[0]['id']}"
    done = client.post(url, headers=auth(admin), json={"approve": True}).json()
    assert done["status"] == "done" and done["result"]["task"] == "CRM-1"
    assert [t["title"] for t in client.get(f"/api/v1/projects/{proj['id']}/tasks", headers=auth(admin)).json()] == ["Rédiger le plan de recette"]
    assert client.post(url, headers=auth(admin), json={"approve": True}).status_code == 422  # handled once

    conv = r.json()["conversation"]["id"]
    hist = client.get(f"/api/v1/agents/{pm['id']}/conversations", headers=auth(admin)).json()
    assert [c["id"] for c in hist] == [conv]
    stored = client.get(f"/api/v1/agents/{pm['id']}/conversations/{conv}", headers=auth(admin)).json()
    assert stored["messages"][-1]["meta"]["pending_actions"][0]["status"] == "done"
    # Another tenant cannot touch it.
    other = client.get("/api/v1/agents", headers=auth(two_tenants["token_b"])).json()
    assert all(a["id"] != pm["id"] for a in other)
    assert client.post(url, headers=auth(two_tenants["token_b"]), json={"approve": False}).status_code == 404


def test_tools_respect_user_rights_sources_and_quotas(client: TestClient, two_tenants: dict, planner: Planner) -> None:  # noqa: F811
    admin = two_tenants["token_a"]
    _provider(client, admin)
    t1 = client.post("/api/v1/document-types", headers=auth(admin), json={"code": "legal_contract", "name": "Contrat juridique"}).json()
    assert "id" in t1, t1
    for name, type_id in (("Contrat Atlas.txt", t1["id"]), ("Note Atlas.txt", None)):
        client.post("/api/v1/documents", headers=auth(admin), files={"file": (name, f"Document {name} fournisseur Atlas".encode(), "text/plain")},
                    data={"document_type_id": type_id} if type_id else {})

    # A custom agent restricted to contracts, with a daily quota of 1 message per user.
    bad = client.post("/api/v1/agents", headers=auth(admin), json={"code": "legal", "name": "Juriste", "role": "Juriste",
                                                                   "system_prompt": "Tu es juriste d'entreprise.", "tools": ["rm_rf"]})
    assert bad.status_code == 422
    legal = client.post("/api/v1/agents", headers=auth(admin), json={
        "code": "legal", "name": "Juriste IA", "role": "Juriste", "system_prompt": "Tu es juriste d'entreprise.",
        "tools": ["search_documents", "read_document"], "sources": {"document_type_ids": [t1["id"]]},
        "user_daily_message_quota": 1}).json()
    assert legal["sources"]["document_type_ids"] == [t1["id"]]

    planner.script = [{"tool": "search_documents", "args": {"q": "Atlas"}, "message": ""}, {"tool": None, "message": "1 contrat."}]
    r = client.post(f"/api/v1/agents/{legal['id']}/ask", headers=auth(admin), json={"message": "Contrats Atlas ?"}).json()
    found = r["message"]["meta"]["actions"][0]["result"]
    assert found["total"] == 1 and found["documents"][0]["title"].startswith("Contrat")
    # Quota reached for today.
    q = client.post(f"/api/v1/agents/{legal['id']}/ask", headers=auth(admin), json={"message": "Et encore ?"})
    assert q.status_code == 429 and q.json()["error"]["code"] == "agent_quota_exceeded"

    # A standard user: no admin fields, cannot configure agents, disabled agents disappear.
    client.post("/api/v1/users", headers=auth(admin), json={"email": "u@acme.example.com", "full_name": "User", "password": PASSWORD,
                                                            "role_codes": ["standard_user"]})
    user = login(client, "u@acme.example.com")["access_token"]
    mine = _agents(client, user)
    assert "system_prompt" not in mine["legal"]
    assert client.post("/api/v1/agents", headers=auth(user), json={"code": "x1", "name": "x", "role": "x",
                                                                   "system_prompt": "xxxxxxxxxxxx"}).status_code == 403
    client.put(f"/api/v1/agents/{legal['id']}", headers=auth(admin), json={**{k: legal[k] for k in ("name", "role", "system_prompt")},
                                                                         "tools": ["search_documents"], "status": "disabled"})
    assert "legal" not in _agents(client, user)
    assert client.post(f"/api/v1/agents/{legal['id']}/ask", headers=auth(user), json={"message": "?"}).status_code == 403
    # System agents can be disabled, not deleted.
    lina = _agents(client, admin)["lina"]
    assert client.delete(f"/api/v1/agents/{lina['id']}", headers=auth(admin)).status_code == 409
    assert client.delete(f"/api/v1/agents/{legal['id']}", headers=auth(admin)).status_code == 200
