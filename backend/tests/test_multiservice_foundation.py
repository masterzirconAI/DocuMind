from __future__ import annotations

import json
from pathlib import Path


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _create_tenant(client, root_token: str, slug: str, email: str) -> None:
    response = client.post("/api/v1/platform/tenants", headers=_auth(root_token), json={
        "name": slug.title(), "slug": slug, "plan_code": "business", "admin_email": email,
        "admin_full_name": f"Admin {slug}", "admin_password": "Str0ngPassword!"})
    assert response.status_code == 201, response.text


def _login(client, email: str) -> str:
    response = client.post("/api/v1/auth/login", json={"email": email, "password": "Str0ngPassword!"})
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def test_tenant_admin_can_create_and_list_services(client, root_token):
    _create_tenant(client, root_token, "services-acme", "admin@services-acme.example.com")
    token = _login(client, "admin@services-acme.example.com")

    created = client.post(
        "/api/v1/services",
        headers=_auth(token),
        json={"code": "FINANCE", "name": "Finance"},
    )
    assert created.status_code == 201, created.text
    assert created.json()["code"] == "FINANCE"
    assert created.json()["member_ids"] == []

    listed = client.get("/api/v1/services", headers=_auth(token))
    assert listed.status_code == 200, listed.text
    assert [item["id"] for item in listed.json()] == [created.json()["id"]]


def test_service_members_must_be_active_members_of_same_tenant(client, root_token):
    _create_tenant(client, root_token, "services-members", "admin@services-members.example.com")
    token = _login(client, "admin@services-members.example.com")

    created = client.post(
        "/api/v1/services",
        headers=_auth(token),
        json={"code": "HR", "name": "Human resources"},
    )
    assert created.status_code == 201, created.text

    response = client.put(
        f"/api/v1/services/{created.json()['id']}/members",
        headers=_auth(token),
        json={"user_ids": ["00000000-0000-0000-0000-000000000001"]},
    )
    assert response.status_code == 422, response.text


def test_business_foundation_manifests_are_valid_and_namespaced():
    root = Path(__file__).resolve().parents[2] / "docs" / "catalog"
    expected = {
        "administration-finance-pme",
        "cabinet-comptable",
        "transit-transport",
        "rh-paie-formation",
        "ged-generique",
    }
    found = set()
    for path in root.glob("*/v1.json"):
        manifest = json.loads(path.read_text(encoding="utf-8"))
        assert manifest["id"] == path.parent.name
        assert manifest["version"]
        assert manifest["roles"]
        assert manifest["document_types"]
        assert manifest["object_types"]
        assert manifest["workflows"]
        found.add(manifest["id"])
    assert found == expected
