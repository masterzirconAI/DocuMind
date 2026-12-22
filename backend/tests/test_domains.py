"""Authorised domains: one organisation manages the people of its domain; others cannot take them."""

from __future__ import annotations

from unittest.mock import patch

from fastapi.testclient import TestClient

from tests.conftest import PASSWORD, auth
from tests.test_pilot import add_user


def test_admin_claims_domain_verified_by_dns_and_manages_its_people(client: TestClient, root_token: str,
                                                                    two_tenants: dict) -> None:
    a, b = auth(two_tenants["token_a"]), auth(two_tenants["token_b"])
    # Public mailbox domains and malformed values are refused.
    assert client.post("/api/v1/tenant/domains", headers=a, json={"domain": "gmail.com"}).json()["error"]["code"] == "public_domain"
    assert client.post("/api/v1/tenant/domains", headers=a, json={"domain": "pas un domaine"}).status_code == 422

    d = client.post("/api/v1/tenant/domains", headers=a, json={"domain": "@Acme-Industrie.FR"}).json()
    assert d["domain"] == "acme-industrie.fr" and d["status"] == "pending" and d["txt_value"].startswith("doctasens-verification=")
    # Another organisation cannot claim it too.
    assert client.post("/api/v1/tenant/domains", headers=b, json={"domain": "acme-industrie.fr"}).json()["error"]["code"] == "domain_taken"
    # Pending: nothing is enforced yet.
    with patch("app.services.domain_service._txt_records", return_value=["v=spf1 -all"]):
        r = client.post(f"/api/v1/tenant/domains/{d['id']}/verify", headers=a)
        assert r.json()["error"]["code"] == "txt_not_found"
    with patch("app.services.domain_service._txt_records", return_value=[d["txt_value"]]):
        assert client.post(f"/api/v1/tenant/domains/{d['id']}/verify", headers=a).json()["status"] == "verified"

    # Organisation B can no longer add people of that domain; A can, and sees them.
    r = client.post("/api/v1/users", headers=b, json={"email": "paul@acme-industrie.fr", "full_name": "Paul", "role_codes": ["standard_user"]})
    assert r.status_code == 403 and r.json()["error"]["code"] == "domain_claimed"
    add_user(client, two_tenants["token_a"], "paul@acme-industrie.fr")
    people = client.get(f"/api/v1/tenant/domains/{d['id']}/people", headers=a).json()
    assert [p["email"] for p in people] == ["paul@acme-industrie.fr"] and people[0]["member"]
    assert client.get("/api/v1/tenant/domains", headers=a).json()[0]["members"] == 1
    # A demo cannot be opened with an address of a claimed domain.
    r = client.post("/api/v1/auth/demo-signup", json={"full_name": "Zoé", "email": "zoe@acme-industrie.fr",
                                                      "organisation": "Autre", "password": PASSWORD, "accept_terms": True})
    assert r.json()["error"]["code"] == "domain_claimed"


def test_pilot_adds_and_approves_domains(client: TestClient, root_token: str, two_tenants: dict) -> None:
    tid_b, b = two_tenants["b"]["id"], auth(two_tenants["token_b"])
    r = client.post(f"/api/v1/platform/tenants/{tid_b}/domains", headers=auth(root_token), json={"domain": "globex-group.com"})
    assert r.status_code == 201 and r.json()["status"] == "verified" and r.json()["verified_by"] == "platform"
    # A domain the admin added waits for DNS proof — or for the Pilot's approval.
    d = client.post("/api/v1/tenant/domains", headers=b, json={"domain": "globex-labs.com"}).json()
    r = client.post(f"/api/v1/platform/tenants/{tid_b}/domains/{d['id']}/approve", headers=auth(root_token))
    assert r.json()["status"] == "verified"
    assert len(client.get(f"/api/v1/platform/tenants/{tid_b}/domains", headers=auth(root_token)).json()) == 2
    # Tenant admins cannot use the Pilot routes; removing works for the Pilot.
    assert client.post(f"/api/v1/platform/tenants/{tid_b}/domains", headers=b, json={"domain": "x-corp.com"}).status_code in (401, 403)
    assert client.delete(f"/api/v1/platform/tenants/{tid_b}/domains/{d['id']}", headers=auth(root_token)).json()["removed"] == "globex-labs.com"
