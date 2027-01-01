"""Phase 5: workflow designer, multi-step approvals, rejection, auto-start, reminders/escalation, isolation."""

from __future__ import annotations

from datetime import datetime, timedelta

from fastapi.testclient import TestClient

from app.services.workflow_service import condition_holds, sweep
from tests.conftest import PASSWORD, auth, login


def add_user(client: TestClient, admin: str, email: str, role: str) -> tuple[str, str]:
    r = client.post("/api/v1/users", headers=auth(admin), json={"email": email, "full_name": email.split("@")[0].title(),
                                                                 "password": PASSWORD, "role_codes": [role]})
    assert r.status_code == 201, r.text
    return r.json()["user"]["id"], login(client, email)["access_token"]


def my_id(client: TestClient, token: str) -> str:
    me = client.get("/api/v1/auth/me", headers=auth(token)).json()
    return me.get("user", me)["id"]


def roles(client: TestClient, token: str) -> dict[str, str]:
    return {r["code"]: r["id"] for r in client.get("/api/v1/roles", headers=auth(token)).json()}


def text_doc(client: TestClient, token: str, name: str = "note.txt", **data: str) -> dict:
    r = client.post("/api/v1/documents", headers=auth(token), data=data,
                    files={"file": (name, b"Demande d'achat de mobilier pour le siege social.", "text/plain")})
    assert r.status_code == 201, r.text
    return r.json()


def test_definition_validation(client: TestClient, two_tenants: dict) -> None:
    admin = two_tenants["token_a"]
    url = "/api/v1/workflows/definitions"
    assert client.post(url, headers=auth(admin), json={"name": "Vide", "steps": []}).status_code == 422
    bad = {"name": "X", "steps": [{"name": "A", "assignee": {"kind": "user", "id": "00000000-0000-0000-0000-000000000001"}}]}
    r = client.post(url, headers=auth(admin), json=bad)
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_workflow"
    other_role = roles(client, two_tenants["token_b"])["tenant_admin"]  # a role of another tenant
    r = client.post(url, headers=auth(admin), json={"name": "Y", "steps": [
        {"name": "A", "assignee": {"kind": "role", "id": other_role}}]})
    assert r.status_code == 404


def test_two_step_approval_with_notifications(client: TestClient, two_tenants: dict) -> None:
    admin = two_tenants["token_a"]
    chef_id, chef = add_user(client, admin, "chef@acme.example.com", "standard_user")
    _, daf = add_user(client, admin, "daf@acme.example.com", "department_admin")
    _, outsider = add_user(client, admin, "out@acme.example.com", "standard_user")
    r = client.post("/api/v1/workflows/definitions", headers=auth(admin), json={
        "name": "Achat", "steps": [
            {"name": "Validation manager", "assignee": {"kind": "user", "id": chef_id}, "due_hours": 48},
            {"name": "Validation DAF", "assignee": {"kind": "role", "id": roles(client, admin)["department_admin"]},
             "mode": "all"}]})
    assert r.status_code == 201, r.text
    definition = r.json()
    doc = text_doc(client, admin)
    started = client.post(f"/api/v1/documents/{doc['id']}/workflows", headers=auth(admin),
                          json={"definition_id": definition["id"]})
    assert started.status_code == 201, started.text
    assert started.json()["status"] == "running" and started.json()["current_step"] == 0
    again = client.post(f"/api/v1/documents/{doc['id']}/workflows", headers=auth(admin),
                        json={"definition_id": definition["id"]})
    assert again.status_code == 409

    tasks = client.get("/api/v1/workflows/tasks", headers=auth(chef)).json()
    assert len(tasks) == 1 and tasks[0]["step_name"] == "Validation manager" and tasks[0]["due_at"]
    note = client.get("/api/v1/notifications", headers=auth(chef)).json()
    assert note["unread"] >= 1 and note["items"][0]["kind"] == "workflow_task"
    task_id = tasks[0]["id"]
    assert client.post(f"/api/v1/workflows/tasks/{task_id}/decision", headers=auth(outsider),
                       json={"decision": "approve"}).status_code == 403
    assert client.post(f"/api/v1/workflows/tasks/{task_id}/decision", headers=auth(chef),
                       json={"decision": "reject"}).status_code == 422
    r = client.post(f"/api/v1/workflows/tasks/{task_id}/decision", headers=auth(chef),
                    json={"decision": "approve", "comment": "OK pour moi"})
    assert r.status_code == 200 and r.json()["current_step"] == 1
    assert client.post(f"/api/v1/workflows/tasks/{task_id}/decision", headers=auth(chef),
                       json={"decision": "approve"}).status_code == 409

    daf_tasks = client.get("/api/v1/workflows/tasks", headers=auth(daf)).json()
    assert [t["step_name"] for t in daf_tasks] == ["Validation DAF"]
    r = client.post(f"/api/v1/workflows/tasks/{daf_tasks[0]['id']}/decision", headers=auth(daf),
                    json={"decision": "approve"})
    assert r.json()["status"] == "approved" and r.json()["finished_at"]

    history = client.get(f"/api/v1/documents/{doc['id']}/workflows", headers=auth(admin)).json()
    assert history[0]["status"] == "approved"
    decided = [t for t in history[0]["tasks"] if t["status"] == "approved"]
    assert {t["decided_by_name"] for t in decided} == {"Chef", "Daf"}
    items = client.get("/api/v1/notifications", headers=auth(admin)).json()["items"]
    assert any(n["kind"] == "workflow_result" for n in items)
    assert client.post("/api/v1/notifications/read", headers=auth(chef)).status_code == 200
    assert client.get("/api/v1/notifications", headers=auth(chef)).json()["unread"] == 0
    done = client.get("/api/v1/workflows/tasks", headers=auth(chef), params={"status": "done"}).json()
    assert done[0]["comment"] == "OK pour moi"


def test_rejection_rejects_document_and_cancel(client: TestClient, two_tenants: dict) -> None:
    admin = two_tenants["token_a"]
    d = client.post("/api/v1/workflows/definitions", headers=auth(admin), json={
        "name": "Contrôle", "steps": [{"name": "Contrôle", "assignee": {"kind": "user", "id": my_id(client, admin)}}]}).json()
    doc = text_doc(client, admin)
    client.post(f"/api/v1/documents/{doc['id']}/workflows", headers=auth(admin), json={"definition_id": d["id"]})
    task = client.get("/api/v1/workflows/tasks", headers=auth(admin)).json()[0]
    r = client.post(f"/api/v1/workflows/tasks/{task['id']}/decision", headers=auth(admin),
                    json={"decision": "reject", "comment": "Montant non justifié"})
    assert r.json()["status"] == "rejected"
    assert client.get(f"/api/v1/documents/{doc['id']}", headers=auth(admin)).json()["status"] == "rejected"

    doc2 = text_doc(client, admin, "autre.txt")
    inst = client.post(f"/api/v1/documents/{doc2['id']}/workflows", headers=auth(admin),
                       json={"definition_id": d["id"]}).json()
    r = client.post(f"/api/v1/workflows/instances/{inst['id']}/cancel", headers=auth(admin))
    assert r.json()["status"] == "cancelled"
    assert all(t["status"] == "cancelled" for t in r.json()["tasks"])
    tb = two_tenants["token_b"]  # isolation: the other tenant sees nothing and cannot act
    assert client.get("/api/v1/workflows/definitions", headers=auth(tb)).json() == []
    assert client.post(f"/api/v1/workflows/instances/{inst['id']}/cancel", headers=auth(tb)).status_code == 404
    assert client.post(f"/api/v1/workflows/tasks/{task['id']}/decision", headers=auth(tb),
                       json={"decision": "approve"}).status_code == 404


def test_auto_start_on_publication_for_a_document_type(client: TestClient, two_tenants: dict) -> None:
    admin = two_tenants["token_a"]
    dtype = client.post("/api/v1/document-types", headers=auth(admin), json={
        "code": "purchase_request", "name": "Demande d'achat", "fields": []}).json()
    client.post("/api/v1/workflows/definitions", headers=auth(admin), json={
        "name": "Demandes d'achat", "trigger": {"mode": "on_publish", "document_type_id": dtype["id"]},
        "steps": [{"name": "Accord", "assignee": {"kind": "user", "id": my_id(client, admin)}}]})
    typed = text_doc(client, admin, "da.txt", document_type_id=dtype["id"])
    untyped = text_doc(client, admin, "libre.txt")
    assert client.get(f"/api/v1/documents/{typed['id']}", headers=auth(admin)).json()["status"] == "published"
    flows = client.get(f"/api/v1/documents/{typed['id']}/workflows", headers=auth(admin)).json()
    assert len(flows) == 1 and flows[0]["trigger"] == "automatic"
    assert client.get(f"/api/v1/documents/{untyped['id']}/workflows", headers=auth(admin)).json() == []


def test_conditions() -> None:
    assert condition_holds("1 250,50", "gt", 1000)
    assert not condition_holds("800", "gt", "1000")
    assert condition_holds("Atlas Fournitures", "contains", "atlas")
    assert condition_holds("EUR", "eq", "eur")
    assert not condition_holds(None, "gt", 5)
    assert condition_holds(None, "neq", "x")


def test_reminder_and_escalation(client: TestClient, two_tenants: dict) -> None:
    admin = two_tenants["token_a"]
    slow_id, slow = add_user(client, admin, "slow@acme.example.com", "standard_user")
    d = client.post("/api/v1/workflows/definitions", headers=auth(admin), json={
        "name": "Urgent", "steps": [{"name": "Visa", "assignee": {"kind": "user", "id": slow_id}, "due_hours": 2,
                                     "remind_before_hours": 1,
                                     "escalate_to": {"kind": "user", "id": my_id(client, admin)}}]}).json()
    doc = text_doc(client, admin)
    client.post(f"/api/v1/documents/{doc['id']}/workflows", headers=auth(admin), json={"definition_id": d["id"]})
    due = datetime.fromisoformat(client.get("/api/v1/workflows/tasks", headers=auth(slow)).json()[0]["due_at"])
    assert sweep(now=due - timedelta(minutes=90)) == {"reminded": 0, "escalated": 0}
    assert sweep(now=due - timedelta(minutes=30))["reminded"] == 1
    assert sweep(now=due + timedelta(minutes=1))["escalated"] == 1
    assert sweep(now=due + timedelta(minutes=2))["escalated"] == 0  # once only
    kinds = [n["kind"] for n in client.get("/api/v1/notifications", headers=auth(slow)).json()["items"]]
    assert "workflow_reminder" in kinds
    mine = client.get("/api/v1/workflows/tasks", headers=auth(admin)).json()
    assert len(mine) == 1 and mine[0]["is_escalation"] is True
    r = client.post(f"/api/v1/workflows/tasks/{mine[0]['id']}/decision", headers=auth(admin), json={"decision": "approve"})
    assert r.json()["status"] == "approved"
    assert client.get("/api/v1/workflows/tasks", headers=auth(slow)).json() == []  # closed by the escalation


def test_startable_workflows_respect_starter_roles_and_document_type(client: TestClient, two_tenants: dict) -> None:
    admin = two_tenants["token_a"]
    _, user = add_user(client, admin, "agent@acme.example.com", "standard_user")
    r = roles(client, admin)
    me = my_id(client, admin)
    url = "/api/v1/workflows/definitions"
    step = [{"name": "Contrôle", "assignee": {"kind": "user", "id": me}}]
    open_wf = client.post(url, headers=auth(admin), json={"name": "Circuit ouvert", "steps": step}).json()
    admins_only = client.post(url, headers=auth(admin), json={"name": "Réservé DAF", "steps": step,
                                                              "trigger": {"starter_role_ids": [r["department_admin"]]}}).json()
    assert admins_only["trigger"]["starter_role_ids"] == [r["department_admin"]]
    other_type = client.get("/api/v1/document-types", headers=auth(admin)).json()[0]["id"]
    client.post(url, headers=auth(admin), json={"name": "Pour un autre type", "steps": step, "trigger": {"document_type_id": other_type}})

    doc = text_doc(client, user, "piece.txt")
    offered = client.get(f"/api/v1/documents/{doc['id']}/startable-workflows", headers=auth(user)).json()
    assert [w["name"] for w in offered] == ["Circuit ouvert"] and offered[0]["stages"] == ["Contrôle"]
    denied = client.post(f"/api/v1/documents/{doc['id']}/workflows", headers=auth(user), json={"definition_id": admins_only["id"]})
    assert denied.status_code == 403 and denied.json()["error"]["code"] == "workflow_not_allowed"
    ok = client.post(f"/api/v1/documents/{doc['id']}/workflows", headers=auth(user), json={"definition_id": open_wf["id"]})
    assert ok.status_code == 201, ok.text
    # once running it is no longer offered; the tenant admin (department_admin role not held) still sees only allowed ones
    assert client.get(f"/api/v1/documents/{doc['id']}/startable-workflows", headers=auth(user)).json() == []
