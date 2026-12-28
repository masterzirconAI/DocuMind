"""Self-service free demo: organisation + administrator + demo licence, time-boxed, then locked until the Pilot acts."""

from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import text

from app.database.session import get_engine
from tests.conftest import PASSWORD, auth, login

BODY = {"full_name": "Inès Martin", "email": "ines@atelier.example.com", "organisation": "Atelier Lumière",
        "password": PASSWORD, "accept_terms": True}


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


def test_public_offers_list_real_plans_without_auth(client: TestClient) -> None:
    r = client.get("/api/v1/public/offers")
    assert r.status_code == 200
    data = r.json()
    codes = [p["code"] for p in data["plans"]]
    assert "demo" not in codes and {"starter", "business"} <= set(codes)
    assert data["demo"]["days"] == 3 and all(p["modules"] for p in data["plans"])


def test_demo_has_every_module_with_limits_and_one_demo_per_company(client: TestClient) -> None:
    from app.services.license_service import MODULES

    assert client.post("/api/v1/auth/demo-check", json={"email": "paul@lumiere-industrie.fr"}).json() == {"status": "ok", "pro": True}
    assert client.post("/api/v1/auth/demo-check", json={"email": "paul@gmail.com"}).json()["pro"] is False
    s = client.post("/api/v1/auth/demo-signup", json={**BODY, "email": "ines@lumiere-industrie.fr"}).json()
    assert client.get("/api/v1/users", headers=auth(s["access_token"])).status_code == 200  # signed in as administrator
    with get_engine().begin() as conn:
        conn.execute(text("SELECT set_config('app.bypass_rls', 'on', true)"))
        n = conn.execute(text("SELECT count(*) FROM tenant_modules WHERE tenant_id = :t AND enabled"), {"t": s["tenant"]["id"]}).scalar()
        quotas = dict(conn.execute(text("SELECT metric, limit_value FROM tenant_quotas WHERE tenant_id = :t"), {"t": s["tenant"]["id"]}).all())
    assert n == len(MODULES) and quotas["documents"] == 500 and quotas["users"] == 5
    # a colleague of the same company: told the organisation already had a demo, may prolong it once by 3 days
    chk = client.post("/api/v1/auth/demo-check", json={"email": "marc@lumiere-industrie.fr"}).json()
    assert chk["status"] == "organisation_had_demo" and chk["organisation"] == "Atelier Lumière" and chk["can_extend"]
    assert chk["admin"].startswith("i") and "ines" not in chk["admin"]
    r = client.post("/api/v1/auth/demo-signup", json={**BODY, "email": "marc@lumiere-industrie.fr"})
    assert r.json()["error"]["code"] == "organisation_had_demo"
    _expire(s["tenant"]["slug"])
    ext = client.post("/api/v1/auth/demo-extend", json={"email": "marc@lumiere-industrie.fr"})
    assert ext.status_code == 200, ext.text
    assert client.post("/api/v1/auth/login", json={"email": "ines@lumiere-industrie.fr", "password": PASSWORD}).status_code == 200
    assert client.post("/api/v1/auth/demo-extend", json={"email": "marc@lumiere-industrie.fr"}).json()["error"]["code"] == "already_extended"
    assert client.post("/api/v1/auth/demo-check", json={"email": "marc@lumiere-industrie.fr"}).json()["can_extend"] is False
    assert client.post("/api/v1/auth/demo-extend", json={"email": "x@gmail.com"}).status_code == 404
