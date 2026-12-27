"""External sharing: permission, one or several documents, live filter, password, download, expiry, revoke, isolation."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.database.session import session_scope
from app.models import ExternalShare
from tests.conftest import PASSWORD, auth, login


@pytest.fixture(autouse=True)
def _external_sharing_on(client: TestClient, two_tenants: dict) -> None:
    """External sharing is off until each organisation's administrator turns it on."""
    for t in ("token_a", "token_b"):
        assert client.put("/api/v1/shares/settings", headers=auth(two_tenants[t]), json={"external_enabled": True}).status_code == 200

def doc(client: TestClient, token: str, name: str, text: bytes = b"Contenu du document partage.", **data: str) -> str:
    r = client.post("/api/v1/documents", headers=auth(token), data=data, files={"file": (name, text, "text/plain")})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def token_of(link: str) -> str:
    return link.rsplit("/s/", 1)[1]


def test_only_users_allowed_by_their_admin_can_share(client: TestClient, two_tenants: dict) -> None:
    admin = two_tenants["token_a"]
    d = doc(client, admin, "a.txt")
    client.post("/api/v1/users", headers=auth(admin), json={"email": "std@acme.example.com", "full_name": "Std",
                                                            "password": PASSWORD, "role_codes": ["standard_user"]})
    std = login(client, "std@acme.example.com")["access_token"]
    body = {"recipient_email": "client@external.example.org", "document_ids": [d]}
    r = client.post("/api/v1/shares", headers=auth(std), json=body)
    assert r.status_code == 403  # standard users do not hold document:share by default
    # the admin grants it through a custom role
    role = client.post("/api/v1/roles", headers=auth(admin), json={
        "code": "sharer", "name": "Partage externe", "permissions": ["document:read", "document:share"]})
    assert role.status_code == 201, role.text
    me = client.get("/api/v1/users", headers=auth(admin)).json()
    std_id = next(m["user"]["id"] for m in me if m["user"]["email"] == "std@acme.example.com")
    client.patch(f"/api/v1/users/{std_id}", headers=auth(admin), json={"role_codes": ["standard_user", "sharer"]})
    std = login(client, "std@acme.example.com")["access_token"]
    assert client.post("/api/v1/shares", headers=auth(std), json=body).status_code == 201


def test_single_and_multiple_documents_share(client: TestClient, two_tenants: dict) -> None:
    admin = two_tenants["token_a"]
    a = doc(client, admin, "contrat.txt")
    b = doc(client, admin, "annexe.txt")
    hidden = doc(client, admin, "confidentiel.txt")
    r = client.post("/api/v1/shares", headers=auth(admin), json={
        "recipient_email": "Avocat@Cabinet.example.org", "recipient_name": "Me Durand", "message": "Pièces du dossier",
        "document_ids": [a, b], "expires_in_days": 3, "allow_download": False})
    assert r.status_code == 201, r.text
    share = r.json()
    assert share["mode"] == "documents" and share["status"] == "active"
    assert share["recipient_email"] == "avocat@cabinet.example.org"
    assert share["email_status"] == "not_configured"  # no SMTP configured: never claims it was sent
    token = token_of(share["link"])

    info = client.get(f"/api/v1/public/shares/{token}").json()
    assert info["document_count"] == 2 and info["password_required"] is False and info["allow_download"] is False
    listing = client.get(f"/api/v1/public/shares/{token}/documents").json()
    assert {d["id"] for d in listing["items"]} == {a, b}
    assert client.get(f"/api/v1/public/shares/{token}/documents", params={"q": "annexe"}).json()["items"][0]["id"] == b
    view = client.get(f"/api/v1/public/shares/{token}/documents/{a}/file")
    assert view.status_code == 200 and view.content == b"Contenu du document partage."
    assert "inline" in view.headers["content-disposition"]
    assert client.get(f"/api/v1/public/shares/{token}/documents/{a}/file", params={"download": True}).status_code == 403
    assert client.get(f"/api/v1/public/shares/{token}/documents/{hidden}/file").status_code == 404

    log = client.get(f"/api/v1/shares/{share['id']}/accesses", headers=auth(admin)).json()
    assert {"open", "view"} <= {x["action"] for x in log}
    mine = client.get("/api/v1/shares", headers=auth(admin)).json()
    assert mine[0]["access_count"] >= 2

    revoked = client.post(f"/api/v1/shares/{share['id']}/revoke", headers=auth(admin)).json()
    assert revoked["status"] == "revoked"
    assert client.get(f"/api/v1/public/shares/{token}").status_code == 410
    assert client.get(f"/api/v1/public/shares/{token}/documents/{a}/file").status_code == 410


def test_filter_share_is_live_and_password_protected(client: TestClient, two_tenants: dict) -> None:
    admin = two_tenants["token_a"]
    folder = client.post("/api/v1/folders", headers=auth(admin), json={"name": "Dossier client"}).json()
    first = doc(client, admin, "f1.txt", folder_id=folder["id"])
    doc(client, admin, "ailleurs.txt")
    r = client.post("/api/v1/shares", headers=auth(admin), json={
        "recipient_email": "expert@audit.example.org", "filter": {"folder_id": folder["id"]}, "password": "s3cret-pass"})
    assert r.status_code == 201, r.text
    token = token_of(r.json()["link"])
    assert r.json()["mode"] == "filter" and r.json()["password_protected"] is True

    assert client.get(f"/api/v1/public/shares/{token}").json()["password_required"] is True
    locked = client.get(f"/api/v1/public/shares/{token}/documents")
    assert locked.status_code == 401 and locked.json()["error"]["code"] == "share_password_required"
    bad = client.post(f"/api/v1/public/shares/{token}/unlock", json={"password": "wrong"})
    assert bad.status_code == 401
    access = client.post(f"/api/v1/public/shares/{token}/unlock", json={"password": "s3cret-pass"}).json()["access"]
    items = client.get(f"/api/v1/public/shares/{token}/documents", headers={"X-Share-Access": access}).json()["items"]
    assert [d["id"] for d in items] == [first]
    later = doc(client, admin, "f2.txt", folder_id=folder["id"])  # documents added later are visible (live filter)
    items = client.get(f"/api/v1/public/shares/{token}/documents", params={"access": access}).json()["items"]
    assert {d["id"] for d in items} == {first, later}
    dl = client.get(f"/api/v1/public/shares/{token}/documents/{later}/file", params={"download": True, "access": access})
    assert dl.status_code == 200 and "attachment" in dl.headers["content-disposition"]


def test_validation_expiry_and_isolation(client: TestClient, two_tenants: dict) -> None:
    admin = two_tenants["token_a"]
    d = doc(client, admin, "x.txt")
    url = "/api/v1/shares"
    assert client.post(url, headers=auth(admin), json={"recipient_email": "a@b.example.org"}).status_code == 422
    assert client.post(url, headers=auth(admin), json={"recipient_email": "pas-un-email", "document_ids": [d]}).status_code == 422
    assert client.post(url, headers=auth(admin), json={"recipient_email": "a@b.example.org", "document_ids": [d],
                                                       "expires_in_days": 200}).status_code == 422
    assert client.post(url, headers=auth(admin), json={"recipient_email": "a@b.example.org", "document_ids": [d],
                                                       "password": "short"}).status_code == 422
    other_doc = doc(client, two_tenants["token_b"], "globex.txt")
    assert client.post(url, headers=auth(admin), json={"recipient_email": "a@b.example.org",
                                                       "document_ids": [other_doc]}).status_code == 404
    share = client.post(url, headers=auth(admin), json={"recipient_email": "a@b.example.org", "document_ids": [d]}).json()
    assert client.post(f"/api/v1/shares/{share['id']}/revoke", headers=auth(two_tenants["token_b"])).status_code == 404
    assert client.get("/api/v1/public/shares/not-a-real-token").status_code == 404
    with session_scope(bypass_rls=True) as db:
        s = db.get(ExternalShare, share["id"])
        s.expires_at = datetime.now(UTC) - timedelta(minutes=1)
    r = client.get(f"/api/v1/public/shares/{token_of(share['link'])}")
    assert r.status_code == 410 and r.json()["error"]["code"] == "share_expired"
