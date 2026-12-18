from __future__ import annotations

from fastapi.testclient import TestClient

from tests.conftest import auth
from tests.test_designer_rules import user


def _doc(client: TestClient, token: str, name: str, type_id: str | None = None) -> dict:
    data = {"document_type_id": type_id} if type_id else {}
    return client.post("/api/v1/documents", headers=auth(token), data=data,
                       files={"file": (name, f"contenu {name}".encode(), "text/plain")}).json()


def test_reports_personal_tenant_share_approval_and_access(client: TestClient, two_tenants: dict) -> None:
    admin = two_tenants["token_a"]
    _, alice = user(client, admin, "alice.r@acme.example.com")
    bob_id, bob = user(client, admin, "bob.r@acme.example.com")
    types = {t["code"]: t["id"] for t in client.get("/api/v1/document-types", headers=auth(admin)).json()}
    for i in range(3):
        _doc(client, admin, f"f{i}.txt", types.get("invoice"))
    _doc(client, admin, "c.txt", types.get("contract"))

    cat = client.get("/api/v1/reports/catalogue", headers=auth(alice)).json()
    assert "document_type" in cat["documents"] and "definition" in cat["workflows"]
    prev = client.post("/api/v1/reports/preview", headers=auth(alice), json={"group_by": "document_type"}).json()
    assert prev["total"] >= 4 and prev["rows"][0]["value"] >= 3
    pivot = client.post("/api/v1/reports/preview", headers=auth(alice),
                        json={"group_by": "month", "split_by": "status", "chart": "line"}).json()
    assert pivot["series"] and pivot["rows"][0]["series"]
    assert client.post("/api/v1/reports/preview", headers=auth(alice), json={"metric": "sum"}).status_code == 422

    # organisation report by the admin: visible to all, read-only for users
    org = client.post("/api/v1/reports", headers=auth(admin), json={
        "name": "Volume par type", "scope": "tenant", "definition": {"group_by": "document_type"}}).json()
    assert client.post("/api/v1/reports", headers=auth(alice), json={
        "name": "x", "scope": "tenant", "definition": {}}).status_code == 403
    seen = {r["id"]: r for r in client.get("/api/v1/reports", headers=auth(alice)).json()}
    assert seen[org["id"]]["can_edit"] is False
    assert client.put(f"/api/v1/reports/{org['id']}", headers=auth(alice), json={
        "name": "hack", "scope": "tenant", "definition": {}}).status_code == 403
    assert client.get(f"/api/v1/reports/{org['id']}/run", headers=auth(alice)).json()["total"] >= 4
    copy = client.post(f"/api/v1/reports/{org['id']}/duplicate", headers=auth(alice)).json()
    assert copy["scope"] == "personal" and copy["can_edit"]

    # personal report shared by Alice → pending until the admin approves
    mine = client.post("/api/v1/reports", headers=auth(alice), json={
        "name": "Mes statuts", "definition": {"group_by": "status", "chart": "pie"}}).json()
    assert mine["id"] not in {r["id"] for r in client.get("/api/v1/reports", headers=auth(bob)).json()}
    r = client.put(f"/api/v1/reports/{mine['id']}/share", headers=auth(alice), json={"audience": [{"kind": "tenant"}]}).json()
    assert r["share_status"] == "pending"
    assert mine["id"] not in {x["id"] for x in client.get("/api/v1/reports", headers=auth(bob)).json()}
    assert [x["id"] for x in client.get("/api/v1/reports/pending", headers=auth(admin)).json()] == [mine["id"]]
    assert client.get("/api/v1/reports/pending", headers=auth(alice)).status_code == 403
    client.post(f"/api/v1/reports/{mine['id']}/share-decision", headers=auth(admin), json={"approve": True})
    bob_view = {x["id"]: x for x in client.get("/api/v1/reports", headers=auth(bob)).json()}
    assert bob_view[mine["id"]]["shared_with_me"] and not bob_view[mine["id"]]["can_edit"]
    # editing an approved share sends it back to approval
    upd = client.put(f"/api/v1/reports/{mine['id']}", headers=auth(alice), json={
        "name": "Mes statuts v2", "definition": {"group_by": "status"}}).json()
    assert upd["share_status"] == "pending"
    assert mine["id"] not in {x["id"] for x in client.get("/api/v1/reports", headers=auth(bob)).json()}

    # reports run with the viewer's rights: a user restricted to contracts only
    client.post("/api/v1/roles", headers=auth(admin), json={
        "code": "contracts_only", "name": "Contrats", "permissions": ["document:read", "report:read"],
        "document_type_scope": [types["contract"]]})
    _, carl = user(client, admin, "carl.r@acme.example.com", role="contracts_only")
    rows = client.get(f"/api/v1/reports/{org['id']}/run", headers=auth(carl)).json()["rows"]
    assert [x["label"] for x in rows] == ["Contrat"]
    csv = client.get(f"/api/v1/reports/{org['id']}/export.csv", headers=auth(carl))
    assert csv.status_code == 200 and "Clé;Valeur" in csv.text
    assert bob_id
