"""Processing workspace: workflow queues, per-document workflow state, access explanation."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.conftest import auth
from tests.test_reports import _doc


def test_workspace(client: TestClient, two_tenants: dict) -> None:
    admin = auth(two_tenants["token_a"])
    t = client.post("/api/v1/document-types", headers=admin, json={"code": "contrat_ws", "name": "Contrat", "fields": []}).json()
    d = _doc(client, two_tenants["token_a"], "c-ws.txt", t["id"])
    wf = client.post("/api/v1/workflows/definitions", headers=admin, json={
        "name": "Validation contrat", "kind": "state_machine",
        "states": [{"key": "draft", "name": "Brouillon", "initial": True}, {"key": "review", "name": "Revue juridique", "color": "#f59e0b"},
                   {"key": "ok", "name": "Validé", "final": True, "outcome": "approved"}],
        "transitions": [{"key": "send", "name": "Envoyer en revue", "from": "draft", "to": "review"},
                        {"key": "approve", "name": "Valider", "from": "review", "to": "ok"}]})
    assert wf.status_code in (200, 201), wf.text
    r = client.post(f"/api/v1/documents/{d['id']}/workflows", headers=admin, json={"definition_id": wf.json()["id"]})
    assert r.status_code in (200, 201), r.text
    inst = r.json()
    client.post(f"/api/v1/workflows/instances/{inst['id']}/transitions/send", headers=admin, json={})

    q = client.get("/api/v1/workspace/queues", headers=admin).json()
    w = next(x for x in q["workflows"] if x["workflow"] == "Validation contrat")
    st = next(s for s in w["states"] if s["state"] == "review")
    assert st["label"] == "Revue juridique" and st["count"] == 1 and st["color"] == "#f59e0b"
    assert q["baskets"]["mine"] >= 1

    docs = client.get("/api/v1/workspace/queues/documents", headers=admin, params={"workflow": w["workflow_key"], "state": "review"}).json()
    assert [x["id"] for x in docs["items"]] == [d["id"]]
    states = client.post("/api/v1/workspace/states", headers=admin, json={"ids": [d["id"]]}).json()
    assert states[d["id"]]["label"] == "Revue juridique" and states[d["id"]]["status"] == "running"

    acc = client.get(f"/api/v1/workspace/documents/{d['id']}/access", headers=admin).json()
    assert acc["document_type"] == "Contrat" and acc["me"]["read"] and any(r_["scope"] == "all" for r_ in acc["roles"])
    # another organisation never sees it
    assert client.get(f"/api/v1/workspace/documents/{d['id']}/access", headers=auth(two_tenants["token_b"])).status_code == 404
    assert client.post("/api/v1/workspace/states", headers=auth(two_tenants["token_b"]), json={"ids": [d["id"]]}).json() == {}



def test_workspace_baskets(client: TestClient, two_tenants: dict) -> None:
    admin = auth(two_tenants["token_a"])
    r = client.get("/api/v1/workspace/baskets/checked_out/documents", headers=admin)
    assert r.status_code == 200 and "items" in r.json()
    assert client.get("/api/v1/workspace/baskets/my_tasks/documents", headers=admin).status_code == 200
    assert client.get("/api/v1/workspace/baskets/nope/documents", headers=admin).status_code == 404
