"""Sign in with Google / Microsoft: Pilot configuration, safe account matching, full redirect flow (provider mocked)."""

from __future__ import annotations

from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

from fastapi.testclient import TestClient

from app.services.sso_service import ExternalIdentity
from tests.conftest import auth

META = {"authorization_endpoint": "https://accounts.example.test/auth", "token_endpoint": "https://accounts.example.test/token",
        "jwks_uri": "https://accounts.example.test/keys"}


def _configure(client: TestClient, root: str, provider: str = "google", **extra: object) -> dict:
    body = {"client_id": "client-123.apps", "client_secret": "super-secret-value", "enabled": True, **extra}
    r = client.put(f"/api/v1/platform/sso/{provider}", headers=auth(root), json=body)
    assert r.status_code == 200, r.text
    return r.json()


def _sign_in(client: TestClient, ext: ExternalIdentity, provider: str = "google"):  # type: ignore[no-untyped-def]
    with patch("app.services.sso_service._metadata", return_value=META):
        r = client.get(f"/api/v1/auth/sso/{provider}/start", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith(META["authorization_endpoint"])
    q = parse_qs(urlparse(r.headers["location"]).query)
    assert q["code_challenge_method"] == ["S256"] and q["redirect_uri"][0].endswith(f"/auth/sso/{provider}/callback")
    state_cookie = r.cookies.get("documind_sso")
    with patch("app.services.sso_service._metadata", return_value=META), \
         patch("app.services.sso_service._identity", return_value=ext):
        return client.get(f"/api/v1/auth/sso/{provider}/callback", params={"code": "abc", "state": q["state"][0]},
                          cookies={"documind_sso": state_cookie}, follow_redirects=False)


def test_pilot_configures_providers_without_exposing_secrets(client: TestClient, root_token: str, two_tenants: dict) -> None:
    assert [(x["id"], x["enabled"]) for x in client.get("/api/v1/auth/sso/providers").json()] == [("google", False), ("microsoft", False)]
    r = client.put("/api/v1/platform/sso/google", headers=auth(root_token), json={"client_id": "x", "enabled": True})
    assert r.json()["error"]["code"] == "sso_incomplete"
    v = _configure(client, root_token)
    assert v["enabled"] and v["client_secret_hint"] == "…alue" and "super-secret" not in r.text + str(v)
    # Saving again without a secret keeps the stored one.
    v = _configure(client, root_token, client_secret=None, auto_provision=True)
    assert v["configured"] and v["auto_provision"]
    assert client.get("/api/v1/auth/sso/providers").json()[0]["enabled"] is True
    # Microsoft directory is validated; tenant admins cannot touch the configuration.
    r = client.put("/api/v1/platform/sso/microsoft", headers=auth(root_token), json={"directory": "bad dir/../"})
    assert r.json()["error"]["code"] == "invalid_directory"
    assert client.put("/api/v1/platform/sso/google", headers=auth(two_tenants["token_a"]), json={}).status_code in (401, 403)


def test_sign_in_links_existing_account_and_opens_a_session(client: TestClient, root_token: str, two_tenants: dict) -> None:
    _configure(client, root_token)
    ext = ExternalIdentity(subject="g-1", email="admin@acme.example.com", email_verified=True, name="Admin")
    r = _sign_in(client, ext)
    assert r.status_code == 303 and r.headers["location"].endswith("/login?sso=ok"), r.headers["location"]
    refresh = r.cookies.get("documind_refresh")
    assert refresh
    s = client.post("/api/v1/auth/refresh", cookies={"documind_refresh": refresh}).json()
    assert s["user"]["email"] == "admin@acme.example.com" and s["tenant"]["slug"] == "acme"

    # Unverified e-mail: refused; unknown address without auto-provisioning: refused.
    r = _sign_in(client, ExternalIdentity(subject="g-2", email="admin@globex.example.com", email_verified=False, name=""))
    assert "reason=sso_email_unverified" in r.headers["location"]
    r = _sign_in(client, ExternalIdentity(subject="g-3", email="nobody@nowhere-corp.com", email_verified=True, name=""))
    assert "reason=sso_no_account" in r.headers["location"]
    # A tampered state is refused.
    with patch("app.services.sso_service._metadata", return_value=META):
        r = client.get("/api/v1/auth/sso/google/callback", params={"code": "abc", "state": "forged"},
                       cookies={"documind_sso": "e30.bad"}, follow_redirects=False)
    assert "reason=sso_state" in r.headers["location"]


def test_auto_provisioning_through_a_verified_domain(client: TestClient, root_token: str, two_tenants: dict) -> None:
    _configure(client, root_token, provider="microsoft", directory="contoso.onmicrosoft.com", auto_provision=True)
    tid = two_tenants["a"]["id"]
    client.post(f"/api/v1/platform/tenants/{tid}/domains", headers=auth(root_token), json={"domain": "acme-industrie.fr"})
    ext = ExternalIdentity(subject="tid:oid-9", email="lea@acme-industrie.fr", email_verified=True, name="Léa Durand")
    r = _sign_in(client, ext, provider="microsoft")
    assert r.headers["location"].endswith("/login?sso=ok"), r.headers["location"]
    members = client.get("/api/v1/users", headers=auth(two_tenants["token_a"])).json()
    lea = next(m for m in members if m["user"]["email"] == "lea@acme-industrie.fr")
    assert lea["status"] == "active" and lea["user"]["full_name"] == "Léa Durand"


def test_organisation_sso_set_by_admin_or_pilot_and_enforced(client: TestClient, root_token: str, two_tenants: dict) -> None:
    from tests.conftest import PASSWORD
    from tests.test_pilot import add_user

    a, root = auth(two_tenants["token_a"]), auth(root_token)
    tid = two_tenants["a"]["id"]
    client.post(f"/api/v1/platform/tenants/{tid}/domains", headers=root, json={"domain": "acme-industrie.fr"})
    # The admin configures the organisation's own Microsoft sign-in; mandatory requires it enabled.
    body = {"client_id": "acme-app-id", "client_secret": "acme-secret-xyz", "directory": "acme.onmicrosoft.com", "enabled": False, "enforce": True}
    assert client.put("/api/v1/tenant/sso/microsoft", headers=a, json=body).json()["error"]["code"] == "sso_enforce_disabled"
    v = client.put("/api/v1/tenant/sso/microsoft", headers=a, json={**body, "enabled": True, "auto_provision": True}).json()
    assert v["enabled"] and v["enforce"] and v["client_secret_hint"] == "…-xyz"
    # The Pilot sees and can change the same settings; the other organisation sees nothing.
    pilot_view = client.get(f"/api/v1/platform/tenants/{tid}/sso", headers=root).json()
    assert next(x for x in pilot_view if x["provider"] == "microsoft")["enforce"] is True
    assert all(not x["enabled"] for x in client.get("/api/v1/tenant/sso", headers=auth(two_tenants["token_b"])).json())

    # Discovery by e-mail: the organisation's sign-in is offered and marked required, only for its domain.
    p = {x["id"]: x for x in client.get("/api/v1/auth/sso/providers", params={"email": "paul@acme-industrie.fr"}).json()}
    assert p["microsoft"]["enabled"] and p["microsoft"]["organisation"] and p["microsoft"]["required"] and not p["google"]["enabled"]
    assert not {x["id"]: x for x in client.get("/api/v1/auth/sso/providers", params={"email": "x@other-corp.com"}).json()}["microsoft"]["enabled"]

    # A member of that domain can no longer use a password; the organisation's admin still can (no lock-out).
    add_user(client, two_tenants["token_a"], "paul@acme-industrie.fr")
    r = client.post("/api/v1/auth/login", json={"email": "paul@acme-industrie.fr", "password": PASSWORD})
    assert r.status_code == 403 and r.json()["error"]["code"] == "sso_required" and r.json()["error"]["details"]["providers"] == ["microsoft"]
    assert client.post("/api/v1/auth/login", json={"email": "admin@acme.example.com", "password": PASSWORD}).status_code == 200

    # Signing in through the organisation's app uses its configuration and creates domain accounts.
    with patch("app.services.sso_service._metadata", return_value=META):
        r = client.get("/api/v1/auth/sso/microsoft/start", params={"email": "lea@acme-industrie.fr"}, follow_redirects=False)
    q = parse_qs(urlparse(r.headers["location"]).query)
    assert q["client_id"] == ["acme-app-id"] and q["login_hint"] == ["lea@acme-industrie.fr"]
    ext = ExternalIdentity(subject="tid:oid-lea", email="lea@acme-industrie.fr", email_verified=True, name="Léa")
    with patch("app.services.sso_service._metadata", return_value=META), patch("app.services.sso_service._identity", return_value=ext):
        r = client.get("/api/v1/auth/sso/microsoft/callback", params={"code": "c", "state": q["state"][0]},
                       cookies={"documind_sso": r.cookies.get("documind_sso")}, follow_redirects=False)
    assert r.headers["location"].endswith("/login?sso=ok"), r.headers["location"]

    # The Pilot can lift the obligation.
    client.put(f"/api/v1/platform/tenants/{tid}/sso/microsoft", headers=root, json={**body, "client_secret": None, "enabled": True, "enforce": False})
    assert client.post("/api/v1/auth/login", json={"email": "paul@acme-industrie.fr", "password": PASSWORD}).status_code == 200
