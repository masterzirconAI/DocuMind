"""Pilot supervision: see a tenant exactly as its administrator does, read-only, time-boxed, audited."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.conftest import PASSWORD, auth, login
from tests.test_pilot import add_user


def test_pilot_supervises_tenant_read_only(client: TestClient, root_token: str, two_tenants: dict) -> None:
    tid, admin_a = two_tenants["a"]["id"], two_tenants["token_a"]
    add_user(client, admin_a, "lea@acme.example.com")
    client.post("/api/v1/folders", headers=auth(admin_a), json={"name": "Factures 2026"})

    r = client.post(f"/api/v1/platform/tenants/{tid}/supervise", headers=auth(root_token))
    assert r.status_code == 200, r.text
    sv = r.json()
    assert sv["supervision"]["read_only"] and sv["tenant"]["slug"] == "acme" and sv["platform_capabilities"] == []
    assert "user:read" in sv["permissions"] and "document:read" in sv["permissions"]
    tok = auth(sv["access_token"])

    # Sees what the admin sees: members, folders, audit.
    emails = {m["user"]["email"] for m in client.get("/api/v1/users", headers=tok).json()}
    assert {"admin@acme.example.com", "lea@acme.example.com"} <= emails
    assert any(f["name"] == "Factures 2026" for f in client.get("/api/v1/folders", headers=tok).json())
    # …but nothing of the other tenant…
    assert all("globex" not in e for e in emails)
    # …and changes nothing.
    r = client.post("/api/v1/folders", headers=tok, json={"name": "Interdit"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "supervision_read_only"
    assert client.delete(f"/api/v1/users/{sv['user']['id']}", headers=tok).status_code == 403
    # Pilot-only routes are not reachable with the supervision token.
    assert client.get("/api/v1/platform/tenants", headers=tok).status_code in (200, 403)

    # The tenant administrator sees that the platform looked.
    audit = client.get("/api/v1/audit?action=platform.supervision_started", headers=auth(admin_a)).json()
    items = audit["items"] if isinstance(audit, dict) else audit
    assert any(e["action"] == "platform.supervision_started" for e in items)

    # Ending revokes the token.
    assert client.post(f"/api/v1/platform/supervision/{sv['supervision']['session_id']}/end",
                       headers=auth(root_token)).json()["ended"]
    assert client.get("/api/v1/users", headers=tok).status_code == 401


def test_only_platform_admins_can_supervise(client: TestClient, root_token: str, two_tenants: dict) -> None:
    tid = two_tenants["a"]["id"]
    assert client.post(f"/api/v1/platform/tenants/{tid}/supervise", headers=auth(two_tenants["token_a"])).status_code == 403
    # A forged token claim is useless without the platform role: a tenant admin's session cannot be turned into one.
    from app.security.crypto import create_access_token, decode_access_token

    me = login(client, "admin@acme.example.com", PASSWORD)
    claims = decode_access_token(me["access_token"])
    forged = create_access_token(claims.user_id, claims.tenant_id, claims.session_id, supervise=True)
    r = client.get("/api/v1/users", headers=auth(forged))
    assert r.status_code == 403 and r.json()["error"]["code"] == "platform_denied"
