"""Admins and the Pilot change a person's identity, including the sign-in e-mail, within safe limits."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.conftest import PASSWORD, auth, login
from tests.test_pilot import add_user


def test_admin_changes_name_and_email(client: TestClient, root_token: str, two_tenants: dict) -> None:
    admin = auth(two_tenants["token_a"])
    uid = add_user(client, two_tenants["token_a"], "marie@acme.example.com")
    login(client, "marie@acme.example.com")
    old_cookie = client.cookies.get("documind_refresh")

    r = client.patch(f"/api/v1/users/{uid}", headers=admin, json={
        "email": "Marie.Durand@Acme.example.com", "full_name": "Marie Durand", "locale": "en", "job_title": "Comptable"})
    assert r.status_code == 200, r.text
    assert r.json()["user"]["email"] == "marie.durand@acme.example.com"
    assert r.json()["user"]["full_name"] == "Marie Durand" and r.json()["job_title"] == "Comptable"

    # Sessions of the person are closed; the old address no longer signs in, the new one does.
    client.cookies.set("documind_refresh", old_cookie, path="/api/v1/auth")
    assert client.post("/api/v1/auth/refresh").status_code == 401
    assert client.post("/api/v1/auth/login", json={"email": "marie@acme.example.com", "password": PASSWORD}).status_code == 401
    login(client, "marie.durand@acme.example.com")

    # Duplicate address refused; audited.
    assert client.patch(f"/api/v1/users/{uid}", headers=admin,
                        json={"email": "admin@acme.example.com"}).json()["error"]["code"] == "email_taken"
    events = client.get("/api/v1/audit?action=user.email_changed", headers=admin).json()
    items = events["items"] if isinstance(events, dict) else events
    assert any(e["action"] == "user.email_changed" for e in items)


def test_limits_and_pilot_override(client: TestClient, root_token: str, two_tenants: dict) -> None:
    root, admin_a = auth(root_token), auth(two_tenants["token_a"])
    uid = add_user(client, two_tenants["token_a"], "shared@acme.example.com")
    # The same person also belongs to globex: the acme admin may not change the global sign-in e-mail…
    r = client.post("/api/v1/users", headers=auth(two_tenants["token_b"]),
                    json={"email": "shared@acme.example.com", "full_name": "S", "role_codes": ["standard_user"]})
    assert r.status_code == 201, r.text
    r = client.patch(f"/api/v1/users/{uid}", headers=admin_a, json={"email": "new@acme.example.com"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "multi_tenant_account"

    # …a standard user cannot change e-mails at all…
    standard = add_user(client, two_tenants["token_a"], "std@acme.example.com")
    tok = auth(login(client, "std@acme.example.com")["access_token"])
    assert client.patch(f"/api/v1/users/{standard}", headers=tok, json={"email": "x@acme.example.com"}).status_code == 403

    # …but the Pilot can, and sees the department / job title too.
    tid = two_tenants["a"]["id"]
    r = client.patch(f"/api/v1/platform/tenants/{tid}/users/{uid}", headers=root,
                     json={"email": "shared.new@acme.example.com", "full_name": "Sam Shared", "department": "Finance"})
    assert r.status_code == 200, r.text
    assert r.json()["email"] == "shared.new@acme.example.com" and set(r.json()["changed"]) >= {"email", "department"}
    row = next(u for u in client.get(f"/api/v1/platform/tenants/{tid}/users", headers=root).json() if u["id"] == uid)
    assert row["department"] == "Finance" and row["full_name"] == "Sam Shared"
    login(client, "shared.new@acme.example.com", tenant_slug="acme")


def test_short_sign_in_identifier(client: TestClient, root_token: str, two_tenants: dict) -> None:
    """"pilote" signs in as pilote@<login_alias_domain>; malformed identifiers are rejected before any lookup."""
    from app.core.config import get_settings

    uid = add_user(client, two_tenants["token_a"], f"marc@{get_settings().login_alias_domain}")
    assert uid
    r = client.post("/api/v1/auth/login", json={"email": "Marc", "password": PASSWORD, "tenant_slug": "acme"})
    assert r.status_code == 200, r.text
    assert r.json()["user"]["email"] == f"marc@{get_settings().login_alias_domain}"
    assert client.post("/api/v1/auth/login", json={"email": "marc ; drop", "password": PASSWORD}).status_code == 422


def test_explicit_login_alias(client: TestClient, root_token: str, two_tenants: dict, monkeypatch) -> None:
    from app.core.config import get_settings

    add_user(client, two_tenants["token_a"], "chef@acme.example.com")
    monkeypatch.setattr(get_settings(), "login_aliases", "chef=chef@acme.example.com, x=")
    assert get_settings().login_alias_map() == {"chef": "chef@acme.example.com"}
    r = client.post("/api/v1/auth/login", json={"email": "CHEF", "password": PASSWORD, "tenant_slug": "acme"})
    assert r.status_code == 200 and r.json()["user"]["email"] == "chef@acme.example.com"
