"""Self-service free demo: organisation + administrator + demo licence, time-boxed, then locked until the Pilot acts."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.database.session import get_engine
from tests.conftest import PASSWORD, auth, login

BODY = {"full_name": "Inès Martin", "email": "ines@atelier.example.com", "organisation": "Atelier Lumière",
        "password": PASSWORD, "accept_terms": True}


@pytest.fixture(autouse=True)
def _no_signup_limit() -> Iterator[None]:
    """The hourly per-IP limit is shared (Redis) across test runs, so lift it here."""
    from app.core.config import get_settings

    s = get_settings()
    old, s.demo_signup_per_hour = s.demo_signup_per_hour, 10_000
    yield
    s.demo_signup_per_hour = old


def _expire(slug: str) -> None:
    with get_engine().begin() as conn:
        conn.execute(text("UPDATE tenants SET trial_ends_at = now() - interval '1 minute' WHERE slug = :s"), {"s": slug})


def test_demo_signup_creates_admin_tenant_with_trial(client: TestClient) -> None:
    info = client.get("/api/v1/auth/demo").json()
    assert info == {"enabled": True, "days": 3}

    r = client.post("/api/v1/auth/demo-signup", json=BODY)
    assert r.status_code == 201, r.text
    s = r.json()
    assert s["tenant"]["name"] == "Atelier Lumière" and s["tenant"]["slug"].startswith("atelier-lumiere-")
    assert s["tenant"]["trial_ends_at"] is not None
    assert "user:manage" in s["permissions"] or "user:invite" in s["permissions"] or len(s["permissions"]) > 10
    tok = auth(s["access_token"])
    me_users = client.get("/api/v1/users", headers=tok)
    assert me_users.status_code == 200  # administrator of their own organisation
    assert client.post("/api/v1/folders", headers=tok, json={"name": "Essai"}).status_code in (200, 201)

    # Same e-mail twice → refused; terms are mandatory.
    assert client.post("/api/v1/auth/demo-signup", json=BODY).json()["error"]["code"] == "email_taken"
    r = client.post("/api/v1/auth/demo-signup", json={**BODY, "email": "x@y.example.com", "accept_terms": False})
    assert r.json()["error"]["code"] == "terms_required"


def test_expired_demo_is_locked_until_pilot_extends_or_converts(client: TestClient, root_token: str) -> None:
    s = client.post("/api/v1/auth/demo-signup", json=BODY).json()
    slug, tid, tok = s["tenant"]["slug"], s["tenant"]["id"], auth(s["access_token"])
    _expire(slug)

    r = client.get("/api/v1/folders", headers=tok)
    assert r.status_code == 403 and r.json()["error"]["code"] == "demo_expired"
    r = client.post("/api/v1/auth/login", json={"email": BODY["email"], "password": PASSWORD})
    assert r.status_code == 403 and r.json()["error"]["code"] == "demo_expired"

    # The Pilot sees it and extends it (counted from now).
    tenants = client.get("/api/v1/platform/tenants", headers=auth(root_token)).json()
    assert next(t for t in tenants if t["id"] == tid)["trial_ends_at"] is not None
    r = client.post(f"/api/v1/platform/tenants/{tid}/trial", headers=auth(root_token), json={"extend_days": 3})
    assert r.status_code == 200, r.text
    assert login(client, BODY["email"])["tenant"]["slug"] == slug

    # …then converts it into a customer: no end date any more.
    r = client.post(f"/api/v1/platform/tenants/{tid}/trial", headers=auth(root_token), json={"convert_plan": "business"})
    assert r.status_code == 200 and r.json()["trial_ends_at"] is None and r.json()["plan"]["code"] == "business"
    assert "workflows" in r.json()["modules"]
    # Tenant admins cannot touch the trial themselves.
    assert client.post(f"/api/v1/platform/tenants/{tid}/trial", headers=tok, json={"extend_days": 30}).status_code in (401, 403)
