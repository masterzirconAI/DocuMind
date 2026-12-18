"""State-machine workflows (designer), per-transition rights and rules, my documents in workflows, event handlers."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.conftest import PASSWORD, auth, login


def user(client: TestClient, admin: str, email: str, role: str = "standard_user") -> tuple[str, str]:
    r = client.post("/api/v1/users", headers=auth(admin), json={"email": email, "full_name": email.split("@")[0].title(),
                                                                 "password": PASSWORD, "role_codes": [role]})
    return r.json()["user"]["id"], login(client, email)["access_token"]


def roles(client: TestClient, admin: str) -> dict[str, str]:
    return {r["code"]: r["id"] for r in client.get("/api/v1/roles", headers=auth(admin)).json()}


def machine(client: TestClient, admin: str, reviewer_role: str) -> dict:
    states = [
        {"key": "draft", "name": "Brouillon", "initial": True, "x": 0, "y": 0},
        {"key": "review", "name": "En revue", "document_status": "pending_validation", "x": 200, "y": 0},
        {"key": "approved", "name": "Approuvé", "final": True, "outcome": "approved", "document_status": "published"},
        {"key": "refused", "name": "Refusé", "final": True, "outcome": "rejected", "document_status": "rejected"},
    ]
    transitions = [
        {"key": "submit", "name": "Soumettre", "from": "draft", "to": "review"},
        {"key": "approve", "name": "Approuver", "from": "review", "to": "approved",
         "allowed": [{"kind": "role", "id": reviewer_role}], "conditions": [{"field": "total", "op": "lte", "value": 5000}]},
        {"key": "refuse", "name": "Refuser", "from": "review", "to": "refused",
         "allowed": [{"kind": "role", "id": reviewer_role}], "require_comment": True},
    ]
    r = client.post("/api/v1/workflows/definitions", headers=auth(admin), json={
        "name": "Validation dépense", "kind": "state_machine", "states": states, "transitions": transitions})
    assert r.status_code == 201, r.text
    return r.json()


def test_state_machine_rights_conditions_and_my_documents(client: TestClient, two_tenants: dict) -> None:
    admin = two_tenants["token_a"]
    rid = roles(client, admin)["department_admin"]
    bad = client.post("/api/v1/workflows/definitions", headers=auth(admin), json={
        "name": "X", "kind": "state_machine", "states": [{"key": "a", "initial": True}, {"key": "b"}], "transitions": []})
    assert bad.status_code == 422
    wf = machine(client, admin, rid)
    assert wf["kind"] == "state_machine" and len(wf["transitions"]) == 3
    dtype = client.post("/api/v1/document-types", headers=auth(admin), json={
        "code": "expense", "name": "Note de frais", "fields": [{"technical_name": "total", "display_name": "Total", "data_type": "decimal"}]}).json()
    doc = client.post("/api/v1/documents", headers=auth(admin), data={"document_type_id": dtype["id"]},
                      files={"file": ("nf.txt", b"note de frais", "text/plain")}).json()
    client.put(f"/api/v1/documents/{doc['id']}/metadata", headers=auth(admin), json={"values": {"total": "8000"}, "validate_fields": []})
    inst = client.post(f"/api/v1/documents/{doc['id']}/workflows", headers=auth(admin), json={"definition_id": wf["id"]}).json()
    assert inst["current_state"] == "draft" and [t["key"] for t in inst["available_transitions"]] == ["submit"]
    inst = client.post(f"/api/v1/workflows/instances/{inst['id']}/transitions/submit", headers=auth(admin), json={}).json()
    assert inst["current_state"] == "review"
    assert client.get(f"/api/v1/documents/{doc['id']}", headers=auth(admin)).json()["status"] == "pending_validation"

    _, std = user(client, admin, "std@acme.example.com")
    _, chef = user(client, admin, "chef@acme.example.com", "department_admin")
    assert client.post(f"/api/v1/workflows/instances/{inst['id']}/transitions/approve", headers=auth(std),
                       json={}).status_code == 403
    mine = client.get("/api/v1/workflows/my-documents", headers=auth(chef)).json()
    assert len(mine) == 1 and mine[0]["state"] == "En revue"
    approve = next(t for t in mine[0]["available_transitions"] if t["key"] == "approve")
    assert approve["blocked_by"]  # total 8000 > 5000
    blocked = client.post(f"/api/v1/workflows/instances/{inst['id']}/transitions/approve", headers=auth(chef), json={})
    assert blocked.status_code == 422 and blocked.json()["error"]["code"] == "transition_blocked"
    assert client.post(f"/api/v1/workflows/instances/{inst['id']}/transitions/refuse", headers=auth(chef),
                       json={}).status_code == 422  # comment required
    done = client.post(f"/api/v1/workflows/instances/{inst['id']}/transitions/refuse", headers=auth(chef),
                       json={"comment": "Hors politique"}).json()
    assert done["status"] == "rejected" and done["history"][-1]["comment"] == "Hors politique"
    assert done["history"][-1]["by_name"] == "Chef"
    assert client.get(f"/api/v1/documents/{doc['id']}", headers=auth(admin)).json()["status"] == "rejected"
    assert client.get("/api/v1/workflows/my-documents", headers=auth(std)).json() == []


def test_event_rules(client: TestClient, two_tenants: dict) -> None:
    admin = two_tenants["token_a"]
    folders = {f["name"]: f["id"] for f in client.get("/api/v1/folders", headers=auth(admin)).json()}
    me = client.get("/api/v1/auth/me", headers=auth(admin)).json()
    assert client.post("/api/v1/automation/rules", headers=auth(admin), json={
        "name": "x", "event": "document.exploded", "actions": [{"type": "add_tag", "tag": "x"}]}).status_code == 422
    r = client.post("/api/v1/automation/rules", headers=auth(admin), json={
        "name": "Ranger les contrats", "event": "document.created", "conditions": {"tag": "contrat"},
        "actions": [{"type": "move_to_folder", "folder_id": folders["Contrats"]}, {"type": "add_tag", "tag": "a-relire"},
                    {"type": "notify", "to": {"kind": "user", "id": me["id"]}, "message": "Nouveau contrat déposé"}]})
    assert r.status_code == 201, r.text
    rule = r.json()
    client.post("/api/v1/automation/rules", headers=auth(admin), json={
        "name": "Suivi ouverture", "event": "document.opened", "actions": [{"type": "add_tag", "tag": "consulte"}]})
    doc = client.post("/api/v1/documents", headers=auth(admin), data={"tags": "contrat"},
                      files={"file": ("c.txt", b"contrat cadre", "text/plain")}).json()
    other = client.post("/api/v1/documents", headers=auth(admin), files={"file": ("n.txt", b"note", "text/plain")}).json()
    detail = client.get(f"/api/v1/documents/{doc['id']}", headers=auth(admin)).json()
    assert detail["folder_id"] == folders["Contrats"] and {"a-relire", "consulte"} <= set(detail["tags"])
    assert client.get(f"/api/v1/documents/{other['id']}", headers=auth(admin)).json()["folder_id"] is None
    assert any(n["kind"] == "event_rule" for n in client.get("/api/v1/notifications", headers=auth(admin)).json()["items"])
    runs = client.get(f"/api/v1/automation/rules/{rule['id']}/runs", headers=auth(admin)).json()
    assert len(runs) == 1 and runs[0]["status"] == "done"
    assert client.get("/api/v1/automation/rules", headers=auth(two_tenants["token_b"])).json() == []


def test_notes_discussions_history_owner_and_logs(client: TestClient, root_token: str, two_tenants: dict) -> None:
    admin = two_tenants["token_a"]
    uid, std = user(client, admin, "colla@acme.example.com")
    doc = client.post("/api/v1/documents", headers=auth(admin), files={"file": ("d.txt", b"contrat", "text/plain")}).json()
    url = f"/api/v1/documents/{doc['id']}/comments"
    client.post(url, headers=auth(admin), json={"kind": "note", "private": True, "body": "Note perso"})
    r = client.post(url, headers=auth(admin), json={"body": "@Colla peux-tu relire ?", "mentions": [uid]})
    client.post(url, headers=auth(std), json={"body": "Oui", "parent_id": r.json()["id"]})
    seen_by_std = client.get(url, headers=auth(std)).json()
    assert [c["body"] for c in seen_by_std] == ["@Colla peux-tu relire ?", "Oui"]  # private note hidden
    assert len(client.get(url, headers=auth(admin)).json()) == 3
    assert any(n["kind"] == "mention" for n in client.get("/api/v1/notifications", headers=auth(std)).json()["items"])
    hist = client.get(f"/api/v1/documents/{doc['id']}/history", headers=auth(admin)).json()
    assert {"document.uploaded", "document.discussion_added"} <= {h["action"] for h in hist}
    assert client.put(f"/api/v1/documents/{doc['id']}/owner", headers=auth(admin), json={"user_id": uid}).status_code == 200
    assert client.get(f"/api/v1/documents/{doc['id']}", headers=auth(admin)).json()["owner_id"] == uid
    # events & logs
    logs = client.get("/api/v1/logs", headers=auth(admin), params={"source": "audit", "q": "document"}).json()["items"]
    assert logs and all("document" in x["type"] or "document" in (x["target"] or "") for x in logs)
    pipe = client.get("/api/v1/logs", headers=auth(admin), params={"source": "pipeline"}).json()["items"]
    assert pipe
    assert client.delete("/api/v1/logs/audit", headers=auth(admin), params={"before": "2100-01-01T00:00:00Z"}).status_code == 422
    purged = client.delete("/api/v1/logs/notifications", headers=auth(admin), params={"before": "2100-01-01T00:00:00Z"}).json()
    assert purged["deleted"] >= 0
    platform = client.get("/api/v1/platform/logs", headers=auth(root_token), params={"source": "audit"}).json()
    assert "Acme" in platform["by_tenant"]
    assert client.get("/api/v1/platform/logs", headers=auth(admin)).status_code == 403
