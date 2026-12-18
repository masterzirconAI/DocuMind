"""Access matrix by document type (roles) applied everywhere, and Victor acting within the user's rights."""

from __future__ import annotations

import json
from collections.abc import Iterator

import httpx
import pytest
from fastapi.testclient import TestClient

from app.ai import providers
from tests.conftest import PASSWORD, auth, login


def setup_types(client: TestClient, admin: str) -> tuple[dict, dict, str, str]:
    types = {t["code"]: t for t in client.get("/api/v1/document-types", headers=auth(admin)).json()}
    hr = client.post("/api/v1/document-types", headers=auth(admin), json={"code": "hr_file", "name": "Dossier RH", "fields": []}).json()
    inv = types["invoice"]
    d_inv = client.post("/api/v1/documents", headers=auth(admin), data={"document_type_id": inv["id"]},
                        files={"file": ("facture.txt", b"Facture fournisseur Atlas", "text/plain")}).json()["id"]
    d_hr = client.post("/api/v1/documents", headers=auth(admin), data={"document_type_id": hr["id"]},
                       files={"file": ("salaire.txt", b"Bulletin de salaire confidentiel Atlas", "text/plain")}).json()["id"]
    return inv, hr, d_inv, d_hr


def restricted_user(client: TestClient, admin: str, inv: dict) -> str:
    role = client.post("/api/v1/roles", headers=auth(admin), json={
        "code": "accountant", "name": "Comptable", "permissions": ["document:read", "document:download", "ai_assistant:read"],
        "document_type_scope": [inv["id"]]})
    assert role.status_code == 201, role.text
    assert role.json()["document_type_scope"] == [inv["id"]]
    client.post("/api/v1/users", headers=auth(admin), json={"email": "compta@acme.example.com", "full_name": "Compta",
                                                            "password": PASSWORD, "role_codes": ["accountant"]})
    return login(client, "compta@acme.example.com")["access_token"]


def test_access_matrix_hides_document_types_everywhere(client: TestClient, two_tenants: dict) -> None:
    admin = two_tenants["token_a"]
    inv, hr, d_inv, d_hr = setup_types(client, admin)
    user = restricted_user(client, admin, inv)
    listed = client.get("/api/v1/documents", headers=auth(user)).json()
    assert [d["id"] for d in listed["items"]] == [d_inv]
    assert client.get(f"/api/v1/documents/{d_hr}", headers=auth(user)).status_code == 404
    assert client.get(f"/api/v1/documents/{d_hr}/download", headers=auth(user)).status_code == 404
    assert client.get(f"/api/v1/documents/{d_inv}", headers=auth(user)).status_code == 200
    hits = client.get("/api/v1/search", headers=auth(user), params={"q": "Atlas"}).json()["hits"]
    assert [h["document"]["id"] for h in hits] == [d_inv]
    # the administrator (unrestricted role) still sees both
    assert client.get("/api/v1/documents", headers=auth(admin)).json()["total"] == 2
    bad = client.post("/api/v1/roles", headers=auth(admin), json={"code": "bad_role", "name": "X", "permissions": [],
                                                                  "document_type_scope": ["00000000-0000-0000-0000-000000000000"]})
    assert bad.status_code == 422


class Planner:
    def __init__(self) -> None:
        self.script: list[dict] = []
        self.prompts: list[str] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        self.prompts.append(body["messages"][1]["content"])
        step = self.script.pop(0) if self.script else {"tool": None, "message": "Terminé."}
        return httpx.Response(200, json={"model": "local", "choices": [{"message": {"content": json.dumps(step)}}],
                                         "usage": {"prompt_tokens": 300, "completion_tokens": 30}})


@pytest.fixture
def planner() -> Iterator[Planner]:
    p = Planner()
    providers.transport = httpx.MockTransport(p)
    yield p
    providers.transport = None


def test_victor_searches_reports_and_creates_filters_within_rights(client: TestClient, two_tenants: dict,
                                                                    planner: Planner) -> None:
    admin = two_tenants["token_a"]
    inv, hr, d_inv, d_hr = setup_types(client, admin)
    assert client.post("/api/v1/victor/ask", headers=auth(admin), json={"message": "bonjour"}).status_code == 409
    client.post("/api/v1/ai/providers", headers=auth(admin), json={
        "name": "Local", "kind": "openai_compatible", "base_url": "http://llm.local/v1", "default_model": "local"})

    planner.script = [
        {"tool": "search_documents", "args": {"q": "Atlas"}, "message": ""},
        {"tool": "report", "args": {"group_by": "document_type"}, "message": ""},
        {"tool": "create_view", "args": {"name": "Factures Atlas", "document_type": "invoice", "q": "Atlas"}, "message": ""},
        {"tool": None, "message": "J'ai trouvé 2 documents et créé le filtre « Factures Atlas »."},
    ]
    r = client.post("/api/v1/victor/ask", headers=auth(admin), json={"message": "Trouve les documents Atlas et fais un filtre"})
    assert r.status_code == 200, r.text
    msg = r.json()["message"]
    actions = msg["meta"]["actions"]
    assert [a["tool"] for a in actions] == ["search_documents", "report", "create_view"]
    assert actions[0]["result"]["total"] == 2
    assert {row["key"] for row in actions[1]["result"]["rows"]} == {inv["name"], hr["name"]}
    view_id = actions[2]["result"]["view_id"]
    views = client.get("/api/v1/document-views", headers=auth(admin)).json()
    assert any(v["id"] == view_id and v["scope"] == "personal" for v in views["views"])
    assert "Factures Atlas" in msg["content"]

    # the restricted accountant: Victor cannot see nor name HR documents
    user = restricted_user(client, admin, inv)
    planner.script = [
        {"tool": "search_documents", "args": {"q": "Atlas"}, "message": ""},
        {"tool": "search_documents", "args": {"document_type": "hr_file"}, "message": ""},
        {"tool": None, "message": "Voici ce que je peux vous montrer."},
    ]
    r = client.post("/api/v1/victor/ask", headers=auth(user), json={"message": "Montre-moi tout sur Atlas"}).json()
    acts = r["message"]["meta"]["actions"]
    assert [d["id"] for d in acts[0]["result"]["documents"]] == [d_inv]
    assert "non autorisé" in acts[1]["error"]
    assert "hr_file" not in planner.prompts[-1] and "Dossier RH" not in planner.prompts[-1]
    # Victor conversations do not appear in Lina's list
    assert client.get("/api/v1/lina/conversations", headers=auth(admin)).json() == []
    assert len(client.get("/api/v1/victor/conversations", headers=auth(admin)).json()) == 1


def test_security_groups_and_shared_filters(client: TestClient, two_tenants: dict) -> None:
    admin = two_tenants["token_a"]
    inv, hr, d_inv, d_hr = setup_types(client, admin)
    user = restricted_user(client, admin, inv)  # role: invoices only
    uid = next(m["user"]["id"] for m in client.get("/api/v1/users", headers=auth(admin)).json()
               if m["user"]["email"] == "compta@acme.example.com")
    g = client.post("/api/v1/groups", headers=auth(admin), json={"name": "Paie", "member_ids": [uid],
                                                                 "document_type_scope": [hr["id"]]})
    assert g.status_code == 201, g.text
    user = login(client, "compta@acme.example.com")["access_token"]
    assert client.get("/api/v1/documents", headers=auth(user)).json()["total"] == 2  # the group adds HR files
    # a member shares a personal filter with the group; another member sees it, outsiders do not
    client.post("/api/v1/users", headers=auth(admin), json={"email": "rh2@acme.example.com", "full_name": "RH2",
                                                            "password": PASSWORD, "role_codes": ["standard_user"]})
    uid2 = next(m["user"]["id"] for m in client.get("/api/v1/users", headers=auth(admin)).json()
                if m["user"]["email"] == "rh2@acme.example.com")
    client.put(f"/api/v1/groups/{g.json()['id']}", headers=auth(admin), json={
        "name": "Paie", "member_ids": [uid, uid2], "document_type_scope": [hr["id"]]})
    v = client.post("/api/v1/document-views", headers=auth(user), json={
        "name": "Bulletins", "scope": "personal", "filters": {"document_type_id": hr["id"]},
        "audience": [{"kind": "group", "id": g.json()["id"]}]})
    assert v.status_code == 201, v.text
    other = login(client, "rh2@acme.example.com")["access_token"]
    shared = [x for x in client.get("/api/v1/document-views", headers=auth(other)).json()["views"] if x["name"] == "Bulletins"]
    assert shared and shared[0]["shared_with_me"] is True and shared[0]["can_edit"] is False
    assert not [x for x in client.get("/api/v1/document-views", headers=auth(admin)).json()["views"] if x["name"] == "Bulletins"]
