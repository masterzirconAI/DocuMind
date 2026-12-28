from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select, update

from tests.conftest import auth, login
from tests.test_access_victor import Planner, planner  # noqa: F401 — fixture
from tests.test_designer_rules import user


def _token_from_link(link: str) -> str:
    return link.rsplit("/", 1)[-1]


def test_invitation_link_sets_password_and_activates(client: TestClient, two_tenants: dict) -> None:
    admin = two_tenants["token_a"]
    r = client.post("/api/v1/users", headers=auth(admin), json={
        "email": "newbie@acme.example.com", "full_name": "New Bie", "role_codes": ["standard_user"]}).json()
    assert r["status"] == "invited" and r["invitation_status"] == "not_configured" and "/invitation/" in r["invitation_link"]
    token = _token_from_link(r["invitation_link"])
    info = client.get(f"/api/v1/auth/tokens/{token}").json()
    assert info == {"purpose": "invite", "email": "newbie@acme.example.com", "full_name": "New Bie"}
    assert client.post("/api/v1/auth/tokens/accept", json={"token": token, "password": "weak"}).status_code == 422
    assert client.post("/api/v1/auth/tokens/accept", json={"token": token, "password": "Str0ng-Passw0rd!"}).status_code == 200
    # single use
    assert client.post("/api/v1/auth/tokens/accept", json={"token": token, "password": "Str0ng-Passw0rd!"}).status_code == 422
    assert login(client, "newbie@acme.example.com", "Str0ng-Passw0rd!")["access_token"]
    members = client.get("/api/v1/users", headers=auth(admin)).json()
    assert next(m for m in members if m["user"]["email"] == "newbie@acme.example.com")["status"] == "active"
    # resend only for pending invitations
    uid = next(m for m in members if m["user"]["email"] == "newbie@acme.example.com")["user"]["id"]
    assert client.post(f"/api/v1/users/{uid}/invite", headers=auth(admin)).status_code == 422
    # forgot password never reveals whether the account exists
    assert client.post("/api/v1/auth/forgot-password", json={"email": "nobody@nowhere.example"}).status_code == 200
    assert client.get("/api/v1/auth/tokens/not-a-real-token-but-long-enough").status_code == 422


def test_expired_invitation_is_refused(client: TestClient, two_tenants: dict) -> None:
    from app.database.session import session_scope
    from app.models import ActionToken

    r = client.post("/api/v1/users", headers=auth(two_tenants["token_a"]), json={
        "email": "late@acme.example.com", "full_name": "Late", "role_codes": ["standard_user"]}).json()
    with session_scope(bypass_rls=True) as db:
        db.execute(update(ActionToken).values(expires_at=datetime.now(UTC) - timedelta(minutes=1)))
    assert client.get(f"/api/v1/auth/tokens/{_token_from_link(r['invitation_link'])}").status_code == 422


def test_platform_team_management(client: TestClient, root_token: str, two_tenants: dict) -> None:
    staff = client.get("/api/v1/platform/staff", headers=auth(root_token)).json()
    assert "support_admin" in staff["roles"] and any(m["platform_role"] == "super_admin" for m in staff["members"])
    r = client.post("/api/v1/platform/staff", headers=auth(root_token), json={
        "email": "agent@documind.example.com", "full_name": "Agent Support", "platform_role": "support_admin"}).json()
    assert r["platform_role"] == "support_admin" and r["invitation_link"]
    client.post("/api/v1/auth/tokens/accept", json={"token": _token_from_link(r["invitation_link"]), "password": "Supp0rt-Agent!"})
    agent = login(client, "agent@documind.example.com", "Supp0rt-Agent!")["access_token"]
    # support can work the ticket queue but not administer the platform
    assert client.get("/api/v1/platform/support/tickets", headers=auth(agent)).status_code == 200
    assert client.post("/api/v1/platform/staff", headers=auth(agent), json={
        "email": "x@documind.example.com", "full_name": "X", "platform_role": "auditor"}).status_code == 403
    assert client.post("/api/v1/platform/plans", headers=auth(agent), json={}).status_code in (403, 422)
    # tenant admins have nothing to do here
    assert client.get("/api/v1/platform/staff", headers=auth(two_tenants["token_a"])).status_code == 403
    # role change, removal, last super admin protection
    assert client.put(f"/api/v1/platform/staff/{r['id']}", headers=auth(root_token), json={"platform_role": "auditor"}).json()["platform_role"] == "auditor"
    me = next(m for m in staff["members"] if m["platform_role"] == "super_admin")
    assert client.delete(f"/api/v1/platform/staff/{me['id']}", headers=auth(root_token)).status_code == 422
    assert client.delete(f"/api/v1/platform/staff/{r['id']}", headers=auth(root_token)).status_code == 200
    assert client.get("/api/v1/platform/support/tickets", headers=auth(agent)).status_code in (401, 403)


def test_victor_saves_a_report(client: TestClient, two_tenants: dict, planner: Planner) -> None:  # noqa: F811
    admin = two_tenants["token_a"]
    client.post("/api/v1/ai/providers", headers=auth(admin), json={
        "name": "Local", "kind": "openai_compatible", "base_url": "http://llm.local/v1", "default_model": "local"})
    client.post("/api/v1/documents", headers=auth(admin), files={"file": ("a.txt", b"contenu", "text/plain")})
    planner.script = [
        {"tool": "save_report", "args": {"name": "Documents par statut", "group_by": "status", "chart": "pie"}, "message": ""},
        {"tool": None, "message": "Rapport enregistré."},
    ]
    r = client.post("/api/v1/victor/ask", headers=auth(admin), json={"message": "Enregistre un rapport par statut"}).json()
    act = r["message"]["meta"]["actions"][0]
    assert act["tool"] == "save_report" and act["result"]["link"].startswith("/reports?id=")
    rep = client.get(f"/api/v1/reports/{act['result']['report_id']}", headers=auth(admin)).json()
    assert rep["scope"] == "personal" and rep["definition"]["group_by"] == "status" and rep["definition"]["chart"] == "pie"
    assert client.get(f"/api/v1/reports/{rep['id']}/run", headers=auth(admin)).json()["total"] >= 1


def test_object_event_rules_and_trash_retention(client: TestClient, two_tenants: dict) -> None:
    admin = two_tenants["token_a"]
    uid, colleague = user(client, admin, "objwatch@acme.example.com")
    otype = client.get("/api/v1/object-types", headers=auth(admin)).json()[0]
    bad = client.post("/api/v1/automation/rules", headers=auth(admin), json={
        "name": "x", "event": "object.created", "conditions": {}, "actions": [{"type": "add_tag", "tag": "a"}]})
    assert bad.status_code == 422
    rule = client.post("/api/v1/automation/rules", headers=auth(admin), json={
        "name": "Nouveau fournisseur", "event": "object.created", "conditions": {"object_type_id": otype["id"]},
        "actions": [{"type": "notify", "to": {"kind": "user", "id": uid}, "message": "Nouvelle fiche à vérifier"},
                    {"type": "set_metadata", "field": "statut_controle", "value": "à vérifier"}]})
    assert rule.status_code in (200, 201), rule.text
    obj = client.post("/api/v1/objects", headers=auth(admin), json={
        "object_type_id": otype["id"], "code": "FRN-9001", "name": "Helios SA", "attributes": {}})
    assert obj.status_code == 201, obj.text
    got = client.get(f"/api/v1/objects/{obj.json()['id']}", headers=auth(admin)).json()
    assert got["attributes"].get("statut_controle") == "à vérifier"
    notes = client.get("/api/v1/notifications", headers=auth(colleague)).json()["items"]
    assert any(n["title"] == "Nouvelle fiche à vérifier" for n in notes)
    runs = client.get(f"/api/v1/automation/rules/{rule.json()['id']}/runs", headers=auth(admin)).json()
    assert runs and runs[0]["status"] == "done"

    # trash retention: a document trashed 61 days ago (two-month rule) is purged, a recent one is kept
    from app.database.session import session_scope
    from app.models import Document
    from app.services.document_service import purge_expired_trash

    old = client.post("/api/v1/documents", headers=auth(admin), files={"file": ("old.txt", b"ancien", "text/plain")}).json()
    new = client.post("/api/v1/documents", headers=auth(admin), files={"file": ("new.txt", b"recent", "text/plain")}).json()
    for d in (old, new):
        client.delete(f"/api/v1/documents/{d['id']}", headers=auth(admin))
    with session_scope(bypass_rls=True) as db:
        db.execute(update(Document).where(Document.id == old["id"]).values(deleted_at=datetime.now(UTC) - timedelta(days=61)))
    out = purge_expired_trash()
    assert out["documents"] == 1
    with session_scope(bypass_rls=True) as db:
        ids = {str(i) for i in db.scalars(select(Document.id))}
    assert old["id"] not in ids and new["id"] in ids

    # notes anchored to a page
    doc = client.post("/api/v1/documents", headers=auth(admin), files={"file": ("p.txt", b"x", "text/plain")}).json()
    c = client.post(f"/api/v1/documents/{doc['id']}/comments", headers=auth(admin), json={"kind": "note", "body": "Voir le total", "page": 2}).json()
    assert c["page"] == 2
