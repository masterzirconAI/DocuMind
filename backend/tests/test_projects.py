"""Project management: membership access, Scrum flow, dependencies, analysis, capacity, module gating."""
from __future__ import annotations

from datetime import date, timedelta

from fastapi.testclient import TestClient

from app.security.crypto import decode_access_token
from tests.conftest import PASSWORD, auth, login


def enable_projects(client: TestClient, root_token: str, tenant: dict) -> None:
    tid = tenant.get("id") or tenant.get("tenant", {}).get("id")
    r = client.put(f"/api/v1/platform/tenants/{tid}/modules", headers=auth(root_token), json={"modules": {"projects": True}})
    assert r.status_code == 200, r.text


def _user(client: TestClient, admin: str, email: str, roles: list[str]) -> tuple[str, str]:
    client.post("/api/v1/users", headers=auth(admin), json={"email": email, "full_name": email.split("@")[0].title(),
                                                            "password": PASSWORD, "role_codes": roles})
    token = login(client, email)["access_token"]
    return token, str(decode_access_token(token).user_id)


def test_project_module_is_off_until_enabled(client: TestClient, two_tenants: dict) -> None:
    assert client.get("/api/v1/projects", headers=auth(two_tenants["token_a"])).status_code == 403


def test_scrum_project_end_to_end(client: TestClient, two_tenants: dict, root_token: str) -> None:
    enable_projects(client, root_token, two_tenants["a"])
    admin = two_tenants["token_a"]
    dev, dev_id = _user(client, admin, "dev@acme.example.com", ["standard_user"])
    outsider, _ = _user(client, admin, "outsider@acme.example.com", ["standard_user"])

    today = date.today()
    p = client.post("/api/v1/projects", headers=auth(dev), json={
        "code": "ged", "name": "Refonte GED", "methodology": "scrum", "start_date": (today - timedelta(days=30)).isoformat(),
        "end_date": (today + timedelta(days=20)).isoformat(), "budget_amount": 1000, "hourly_rate": 50, "sprint_length_days": 14})
    assert p.status_code == 201, p.text
    proj = p.json()
    pid = proj["id"]
    assert proj["code"] == "GED" and proj["my_role"] == "manager"

    # Visible to its members only (and to project administrators).
    assert client.get(f"/api/v1/projects/{pid}", headers=auth(outsider)).status_code == 404
    assert [x["code"] for x in client.get("/api/v1/projects", headers=auth(outsider)).json()] == []
    assert client.get(f"/api/v1/projects/{pid}", headers=auth(admin)).json()["my_role"] == "manager"  # project:administer
    assert client.get("/api/v1/projects", headers=auth(two_tenants["token_b"])).status_code in (403, 200)
    if client.get("/api/v1/projects", headers=auth(two_tenants["token_b"])).status_code == 200:
        assert client.get(f"/api/v1/projects/{pid}", headers=auth(two_tenants["token_b"])).status_code == 404

    # Assignees must be members.
    bad = client.post(f"/api/v1/projects/{pid}/tasks", headers=auth(dev), json={"title": "x", "assignee_id": str(decode_access_token(outsider).user_id)})
    assert bad.status_code == 422

    epic = client.post(f"/api/v1/projects/{pid}/tasks", headers=auth(dev), json={"kind": "epic", "title": "Recherche"}).json()
    s1 = client.post(f"/api/v1/projects/{pid}/tasks", headers=auth(dev), json={
        "kind": "story", "title": "Recherche plein texte", "parent_id": epic["id"], "story_points": 5, "assignee_id": dev_id,
        "estimate_hours": 50, "due_date": (today - timedelta(days=2)).isoformat()}).json()
    s2 = client.post(f"/api/v1/projects/{pid}/tasks", headers=auth(dev), json={
        "kind": "story", "title": "Filtres avancés", "parent_id": epic["id"], "story_points": 3}).json()
    assert (s1["key"], s2["key"]) == ("GED-2", "GED-3")

    # Dependencies: s2 waits for s1; cycles refused; cannot finish s2 before s1.
    assert client.post(f"/api/v1/projects/{pid}/tasks/{s2['id']}/dependencies", headers=auth(dev), json={"depends_on_id": s1["id"]}).status_code == 201
    cyc = client.post(f"/api/v1/projects/{pid}/tasks/{s1['id']}/dependencies", headers=auth(dev), json={"depends_on_id": s2["id"]})
    assert cyc.status_code == 409 and cyc.json()["error"]["code"] == "dependency_cycle"
    blocked = client.put(f"/api/v1/projects/{pid}/tasks/{s2['id']}", headers=auth(dev), json={"status": "done"})
    assert blocked.status_code == 409 and "GED-2" in blocked.json()["error"]["message"]

    # Sprint: plan, start (commitment frozen), finish one story, close (rest goes back to backlog).
    sp = client.post(f"/api/v1/projects/{pid}/sprints", headers=auth(dev), json={
        "name": "Sprint 1", "start_date": (today - timedelta(days=10)).isoformat(), "end_date": (today + timedelta(days=3)).isoformat()}).json()
    for s in (s1, s2):
        client.put(f"/api/v1/projects/{pid}/tasks/{s['id']}", headers=auth(dev), json={"sprint_id": sp["id"]})
    started = client.post(f"/api/v1/projects/{pid}/sprints/{sp['id']}/start", headers=auth(dev)).json()
    assert started == {"status": "active", "committed_points": 8}
    client.put(f"/api/v1/projects/{pid}/tasks/{s1['id']}", headers=auth(dev), json={"status": "done", "spent_hours": 10})
    burn = client.get(f"/api/v1/projects/{pid}/sprints/{sp['id']}/burndown", headers=auth(dev)).json()
    assert burn[0]["ideal"] == 8 and [b for b in burn if b["day"] == today.isoformat()][0]["remaining"] == 3

    # Analysis before closing: overdue item is now done, budget = 10 h × 50 € = 500 €.
    a = client.get(f"/api/v1/projects/{pid}/analysis", headers=auth(dev)).json()
    assert a["budget"]["spent"] == 500 and a["budget"]["percent"] == 50
    assert a["waiting_on_dependencies"] == []  # GED-2 is done, GED-3 no longer waits

    closed = client.post(f"/api/v1/projects/{pid}/sprints/{sp['id']}/close", headers=auth(dev), json={
        "review_notes": "Démo OK", "retrospective": {"went_well": ["Entraide"], "to_improve": ["Estimations"], "actions": ["Planning poker"]}})
    assert closed.json()["status"] == "closed"
    tasks = {t["key"]: t for t in client.get(f"/api/v1/projects/{pid}/tasks", headers=auth(dev)).json()}
    assert tasks["GED-3"]["status"] == "backlog" and tasks["GED-3"]["sprint_id"] is None
    assert tasks["GED-3"]["depends_on"] == [s1["id"]]
    vel = client.get(f"/api/v1/projects/{pid}/analysis", headers=auth(dev)).json()
    assert vel["velocity"] == [{"sprint": "Sprint 1", "committed": 8, "completed": 5}] and vel["average_velocity"] == 5
    assert vel["forecast_end"] is not None

    # Risks, milestones (late one turns health red), daily.
    client.post(f"/api/v1/projects/{pid}/risks", headers=auth(dev), json={"title": "Départ d'un expert", "probability": 4, "impact": 5})
    client.post(f"/api/v1/projects/{pid}/milestones", headers=auth(dev), json={"name": "Recette", "due_date": (today - timedelta(days=1)).isoformat()})
    a = client.get(f"/api/v1/projects/{pid}/analysis", headers=auth(dev)).json()
    assert a["health"] == "red" and a["top_risks"][0]["score"] == 20 and a["late_milestones"][0]["name"] == "Recette"
    assert client.post(f"/api/v1/projects/{pid}/daily", headers=auth(dev), json={"yesterday": "GED-2", "today": "GED-3", "blockers": ""}).status_code == 200
    assert client.get(f"/api/v1/projects/{pid}/daily", headers=auth(dev)).json()[0]["today"] == "GED-3"

    # Roles inside the project: a viewer cannot edit; the last manager cannot be demoted.
    client.put(f"/api/v1/projects/{pid}/members/{decode_access_token(outsider).user_id}", headers=auth(dev), json={"role": "viewer"})
    assert client.get(f"/api/v1/projects/{pid}", headers=auth(outsider)).json()["my_role"] == "viewer"
    assert client.post(f"/api/v1/projects/{pid}/tasks", headers=auth(outsider), json={"title": "x"}).status_code == 403
    demote = client.put(f"/api/v1/projects/{pid}/members/{dev_id}", headers=auth(dev), json={"role": "member"})
    assert demote.status_code == 409


def test_capacity_flags_overload_and_conflicts(client: TestClient, two_tenants: dict, root_token: str) -> None:
    enable_projects(client, root_token, two_tenants["a"])
    admin = two_tenants["token_a"]
    _, dev_id = _user(client, admin, "lea@acme.example.com", ["standard_user"])
    today = date.today()
    ids = []
    for code in ("ALPHA", "BETA"):
        pid = client.post("/api/v1/projects", headers=auth(admin), json={"code": code, "name": code}).json()["id"]
        client.put(f"/api/v1/projects/{pid}/members/{dev_id}", headers=auth(admin), json={"role": "member", "weekly_capacity_hours": 35})
        r = client.post(f"/api/v1/projects/{pid}/assignments", headers=auth(admin), json={
            "user_id": dev_id, "start_date": today.isoformat(), "end_date": (today + timedelta(days=30)).isoformat(), "allocation_percent": 60})
        assert r.status_code == 201, r.text
        ids.append(pid)
    client.post(f"/api/v1/projects/{ids[0]}/tasks", headers=auth(admin), json={
        "title": "Gros chantier", "assignee_id": dev_id, "estimate_hours": 60, "due_date": today.isoformat(), "status": "todo"})
    cap = client.get("/api/v1/projects/capacity", headers=auth(admin)).json()
    lea = next(c for c in cap if c["user_id"] == dev_id)
    assert lea["conflicts"], "120 % allocated across ALPHA and BETA"
    week0 = lea["weeks"][0]
    assert week0["allocation_percent"] == 120 and week0["planned_hours"] == 60 and week0["overloaded"]
    assert sorted(week0["projects"]) == ["ALPHA", "BETA"]
