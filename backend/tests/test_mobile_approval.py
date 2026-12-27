"""Mobile app sign-in, enrolled phones, and website sign-ins approved from the phone."""

from __future__ import annotations

import base64
import hashlib
from datetime import UTC, datetime, timedelta
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update

from app.database.session import session_scope
from app.models import LoginChallenge, MobileDevice
from app.services.sso_service import ExternalIdentity
from tests.conftest import PASSWORD, auth
from tests.test_sso import META, _configure

API = "/api/v1/auth"
ADMIN = "admin@acme.example.com"


def phone_login(client: TestClient, email: str = ADMIN, name: str = "iPhone de Léa", **device: object):  # type: ignore[no-untyped-def]
    return client.post(f"{API}/mobile/login", json={"email": email, "password": PASSWORD,
                                                    "device": {"name": name, "platform": "ios", **device}})


def web_login(client: TestClient, email: str = ADMIN):  # type: ignore[no-untyped-def]
    client.cookies.clear()
    return client.post(f"{API}/login", json={"email": email, "password": PASSWORD})


def waiting(client: TestClient, phone: dict) -> list[dict]:
    r = client.get(f"{API}/mobile/approvals", headers=auth(phone["access_token"]))
    assert r.status_code == 200, r.text
    return r.json()


def decide(client: TestClient, phone: dict, approve: bool = True, number: int | None = None):  # type: ignore[no-untyped-def]
    req = waiting(client, phone)[0]
    return client.post(f"{API}/mobile/approvals/{req['id']}/decision", headers=auth(phone["access_token"]),
                       json={"approve": approve, "number": number})


@pytest.fixture
def phone(client: TestClient, two_tenants: dict) -> dict:
    r = phone_login(client)
    assert r.status_code == 200, r.text
    return r.json()


def test_website_sign_in_waits_for_the_phone(client: TestClient, phone: dict) -> None:
    assert phone["device_secret"] and phone["tenant"]["slug"] == "acme"
    r = web_login(client)
    body = r.json()
    assert r.status_code == 202 and body["approval_required"] is True and body["status"] == "pending"
    assert "access_token" not in body and "documind_refresh" not in r.cookies
    assert client.post(f"{API}/approval/complete").json()["error"]["code"] == "approval_pending"

    req = waiting(client, phone)[0]
    assert body["number"] in req["choices"] and len(set(req["choices"])) == 3
    assert "number" not in req and req["tenant_name"] == "Acme" and req["kind"] == "web"

    assert decide(client, phone, number=body["number"]).json() == {"status": "approved"}
    assert client.get(f"{API}/approval").json()["status"] == "approved"
    r = client.post(f"{API}/approval/complete")
    assert r.status_code == 200 and r.json()["user"]["email"] == ADMIN and r.cookies.get("documind_refresh")
    assert client.post(f"{API}/refresh").status_code == 200
    assert waiting(client, phone) == []


def test_an_approval_opens_one_session_in_the_browser_that_asked(client: TestClient, phone: dict) -> None:
    number = web_login(client).json()["number"]
    token = client.cookies.get("documind_approval")
    decide(client, phone, number=number)
    client.cookies.clear()
    assert client.post(f"{API}/approval/complete").status_code == 401  # another browser holds nothing
    cookies = {"documind_approval": token}
    assert client.post(f"{API}/approval/complete", cookies=cookies).status_code == 200
    client.cookies.clear()
    assert client.post(f"{API}/approval/complete", cookies=cookies).json()["error"]["code"] == "approval_expired"
    client.cookies.clear()
    # A website request cannot be redeemed as a phone enrolment.
    assert client.post(f"{API}/mobile/approval/status", json={"approval_token": token}).status_code == 401


@pytest.mark.parametrize("case", ["denied", "wrong_number", "no_number"])
def test_refusal_and_wrong_number_close_the_request(client: TestClient, phone: dict, case: str) -> None:
    number = web_login(client).json()["number"]
    if case == "denied":
        r = decide(client, phone, approve=False)
        assert r.json()["status"] == "denied"
    else:
        r = decide(client, phone, number=(number % 90) + 10 if case == "wrong_number" else None)
        assert r.json()["status"] == "wrong_number"
    assert client.post(f"{API}/approval/complete").json()["error"]["code"] == "approval_denied"
    assert waiting(client, phone) == []


def test_expired_request_opens_nothing_even_once_approved(client: TestClient, phone: dict) -> None:
    number = web_login(client).json()["number"]
    decide(client, phone, number=number)
    with session_scope(bypass_rls=True) as db:
        db.execute(update(LoginChallenge).values(expires_at=datetime.now(UTC) - timedelta(seconds=1)))
    assert client.get(f"{API}/approval").json()["status"] == "expired"
    assert client.post(f"{API}/approval/complete").json()["error"]["code"] == "approval_expired"


def test_only_the_owner_s_phone_can_decide(client: TestClient, phone: dict, two_tenants: dict) -> None:
    number = web_login(client).json()["number"]
    req = waiting(client, phone)[0]
    url, body = f"{API}/mobile/approvals/{req['id']}/decision", {"approve": True, "number": number}
    # A browser session of the same person, opened before the phone was enrolled.
    assert client.post(url, headers=auth(two_tenants["token_a"]), json=body).json()["error"]["code"] == "mobile_only"
    assert client.get(f"{API}/mobile/approvals", headers=auth(two_tenants["token_a"])).status_code == 403
    assert client.delete(f"{API}/devices/{phone['device_id']}", headers=auth(two_tenants["token_a"])).status_code == 403
    # Somebody else's phone.
    other = phone_login(client, "admin@globex.example.com").json()
    assert waiting(client, other) == []
    assert client.post(url, headers=auth(other["access_token"]), json=body).status_code == 404
    assert client.post(url, json=body).status_code == 401


def test_second_phone_needs_the_first_one(client: TestClient, phone: dict) -> None:
    r = phone_login(client, name="Pixel inconnu")
    body = r.json()
    assert r.status_code == 202 and "access_token" not in body
    token = {"approval_token": body["approval_token"]}
    assert client.post(f"{API}/mobile/approval/status", json=token).json()["status"] == "pending"
    assert waiting(client, phone)[0]["device_name"] == "Pixel inconnu"
    decide(client, phone, number=body["number"])
    r = client.post(f"{API}/mobile/approval/complete", json={**token, "device": {"name": "Pixel inconnu", "platform": "android"}})
    assert r.status_code == 200 and r.json()["device_secret"]
    devices = client.get(f"{API}/devices", headers=auth(r.json()["access_token"])).json()
    assert [(d["name"], d["current"]) for d in devices] == [("iPhone de Léa", False), ("Pixel inconnu", True)]


def test_known_phone_signs_in_again_alone(client: TestClient, phone: dict) -> None:
    client.post(f"{API}/logout", headers=auth(phone["access_token"]))
    assert client.post(f"{API}/mobile/refresh", json={"refresh_token": phone["refresh_token"]}).status_code == 401
    r = phone_login(client, id=phone["device_id"], secret=phone["device_secret"])
    assert r.status_code == 200 and r.json()["device_id"] == phone["device_id"] and r.json()["device_secret"] is None
    assert phone_login(client, id=phone["device_id"], secret="x" * 40).status_code == 202


def test_mobile_session_refresh_and_removal(client: TestClient, phone: dict) -> None:
    token = {"refresh_token": phone["refresh_token"]}
    for _ in range(2):  # not rotated: a reply lost on the network must not sign the person out
        r = client.post(f"{API}/mobile/refresh", json=token)
        assert r.status_code == 200 and r.json()["refresh_token"] == phone["refresh_token"]
    # The app's token is worthless as a browser cookie.
    client.cookies.clear()
    assert client.post(f"{API}/refresh", cookies={"documind_refresh": phone["refresh_token"]}).json()["error"]["code"] == "invalid_refresh"
    client.cookies.clear()
    bad = client.post(f"{API}/mobile/refresh", json={**token, "tenant_id": "00000000-0000-0000-0000-000000000001"})
    assert bad.json()["error"]["code"] == "tenant_access_denied"

    assert client.delete(f"{API}/devices/{phone['device_id']}", headers=auth(phone["access_token"])).status_code == 200
    assert client.get(f"{API}/me", headers=auth(phone["access_token"])).status_code == 401
    assert client.post(f"{API}/mobile/refresh", json=token).status_code == 401
    assert web_login(client).status_code == 200  # no phone left: nothing to wait for


def test_admin_resets_a_lost_phone(client: TestClient, phone: dict, two_tenants: dict) -> None:
    members = client.get("/api/v1/users", headers=auth(two_tenants["token_a"])).json()
    me = next(m for m in members if m["user"]["email"] == ADMIN)
    assert me["mobile_devices"] == 1
    url = f"/api/v1/users/{me['user']['id']}/devices"
    assert client.delete(url, headers=auth(two_tenants["token_b"])).status_code == 404  # another organisation
    assert client.delete(url, headers=auth(two_tenants["token_a"])).json() == {"removed": 1}
    assert web_login(client).status_code == 200


def test_push_alert_is_generic_and_dead_tokens_are_forgotten(client: TestClient, phone: dict) -> None:
    h = auth(phone["access_token"])
    assert client.put(f"{API}/mobile/push-token", headers=h, json={"token": "https://evil.test"}).status_code == 422
    assert client.put(f"{API}/mobile/push-token", headers=h, json={"token": "ExponentPushToken[abc]"}).status_code == 200

    class Reply:
        def raise_for_status(self) -> None: ...

        def json(self) -> dict:
            return {"data": [{"status": "error", "details": {"error": "DeviceNotRegistered"}}]}

    with patch("httpx.post", return_value=Reply()) as post:
        assert web_login(client).status_code == 202
    message = post.call_args.kwargs["json"][0]
    assert message["to"] == "ExponentPushToken[abc]" and ADMIN not in str(message) and "Acme" not in str(message)
    with session_scope(bypass_rls=True) as db:
        assert db.query(MobileDevice).one().push_token is None


def _sso(client: TestClient, **params: str):  # type: ignore[no-untyped-def]
    client.cookies.clear()
    ext = ExternalIdentity(subject="g-1", email=ADMIN, email_verified=True, name="Admin")
    with patch("app.services.sso_service._metadata", return_value=META), patch("app.services.sso_service._identity", return_value=ext):
        r = client.get(f"{API}/sso/google/start", params=params, follow_redirects=False)
        state = parse_qs(urlparse(r.headers["location"]).query)["state"][0]
        return client.get(f"{API}/sso/google/callback", params={"code": "abc", "state": state},
                          cookies={"documind_sso": r.cookies["documind_sso"]}, follow_redirects=False)


def test_google_sign_in_also_waits_for_the_phone(client: TestClient, root_token: str, phone: dict) -> None:
    _configure(client, root_token)
    r = _sso(client)
    assert r.headers["location"].endswith("/login?sso=approval") and "documind_refresh" not in r.cookies
    cookies = {"documind_approval": r.cookies["documind_approval"]}
    client.cookies.clear()
    number = client.get(f"{API}/approval", cookies=cookies).json()["number"]
    decide(client, phone, number=number)
    client.cookies.clear()
    assert client.post(f"{API}/approval/complete", cookies=cookies).status_code == 200


def test_google_sign_in_from_the_app_uses_pkce(client: TestClient, root_token: str, two_tenants: dict) -> None:
    _configure(client, root_token)
    verifier = "v" * 64
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    r = _sso(client, app_challenge=challenge)
    assert r.headers["location"].startswith("doctasens://sso?sso=ok&code=") and "documind_refresh" not in r.cookies
    code = parse_qs(urlparse(r.headers["location"]).query)["code"][0]
    body = {"code": code, "device": {"name": "Pixel", "platform": "android"}}
    assert client.post(f"{API}/mobile/sso/exchange", json={**body, "verifier": "w" * 64}).status_code == 403  # intercepted link
    assert client.get(f"{API}/tokens/{code}").status_code == 422  # not a password link
    ok = client.post(f"{API}/mobile/sso/exchange", json={**body, "verifier": verifier})
    assert ok.status_code == 200 and ok.json()["device_secret"]
    assert client.post(f"{API}/mobile/sso/exchange", json={**body, "verifier": verifier}).status_code == 403  # single use
