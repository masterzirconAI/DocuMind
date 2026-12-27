"""Automatic assignment in a workflow state: least loaded person of a role, reserved work, capacity, waiting documents."""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.services.workflow_service import assign_waiting
from tests.conftest import auth
from tests.test_designer_rules import roles, user


def test_load_balancing_assignment(client: TestClient, two_tenants: dict) -> None:
    admin = two_tenants["token_a"]
    rid = roles(client, admin)["department_admin"]
    a_id, a = user(client, admin, "chef1@acme.example.com", "department_admin")
    b_id, b = user(client, admin, "chef2@acme.example.com", "department_admin")
    states = [{"key": "draft", "name": "Brouillon", "initial": True},
              {"key": "review", "name": "Contrôle", "auto_assign": {"pool": [{"kind": "role", "id": rid}], "strategy": "least_loaded",
                                                                       "exclusive": True, "max_open": 1}},
              {"key": "ok", "name": "Validé", "final": True, "outcome": "approved"},
              {"key": "ko", "name": "Refusé", "final": True, "outcome": "rejected"}]
    transitions = [{"key": "submit", "name": "Soumettre", "from": "draft", "to": "review"},
                   {"key": "approve", "name": "Valider", "from": "review", "to": "ok", "allowed": [{"kind": "role", "id": rid}]},
                   {"key": "refuse", "name": "Refuser", "from": "review", "to": "ko", "allowed": [{"kind": "role", "id": rid}], "require_comment": True}]
    wf = client.post("/api/v1/workflows/definitions", headers=auth(admin), json={"name": "Contrôle factures", "kind": "state_machine",
                                                                                "states": states, "transitions": transitions})
    assert wf.status_code == 201, wf.text
    assert wf.json()["states"][1]["auto_assign"]["max_open"] == 1
    insts = []
    for i in range(3):
        d = client.post("/api/v1/documents", headers=auth(admin), files={"file": (f"f{i}.txt", f"facture {i}".encode(), "text/plain")}).json()
        inst = client.post(f"/api/v1/documents/{d['id']}/workflows", headers=auth(admin), json={"definition_id": wf.json()["id"]}).json()
        insts.append(client.post(f"/api/v1/workflows/instances/{inst['id']}/transitions/submit", headers=auth(admin), json={}).json())
    mine_a = client.get("/api/v1/workflows/tasks", headers=auth(a)).json()
    mine_b = client.get("/api/v1/workflows/tasks", headers=auth(b)).json()
    assert len(mine_a) == 1 and len(mine_b) == 1 and mine_a[0]["kind"] == "assignment"  # one each, the third waits (capacity 1)
    assert insts[2]["history"][-1].get("waiting_assignment")
    # reserved: the other manager cannot act on a document assigned to someone else
    doc_a = mine_a[0]["instance_id"]
    assert client.post(f"/api/v1/workflows/instances/{doc_a}/transitions/approve", headers=auth(b), json={}).status_code == 403
    assert client.post(f"/api/v1/workflows/tasks/{mine_a[0]['id']}/decision", headers=auth(a), json={"decision": "approve"}).status_code == 409
    done = client.post(f"/api/v1/workflows/instances/{doc_a}/transitions/approve", headers=auth(a), json={}).json()
    assert done["status"] == "approved"
    assert client.get("/api/v1/workflows/tasks", headers=auth(a)).json() == []
    # the periodic job gives the waiting document to the person who is free again
    assert assign_waiting() == 1
    again = client.get("/api/v1/workflows/tasks", headers=auth(a)).json()
    assert len(again) == 1 and again[0]["instance_id"] == insts[2]["id"]
    assert assign_waiting() == 0
