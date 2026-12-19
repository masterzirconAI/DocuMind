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


def test_service_context_is_required_to_see_service_scoped_folders(client, root_token):
    from app.security.crypto import decode_access_token

    tenant = client.post("/api/v1/platform/tenants", headers=_auth(root_token), json={
        "name": "Scoped Tenant", "slug": "scoped-tenant", "plan_code": "business",
        "admin_email": "admin@scoped-tenant.example.com", "admin_full_name": "Scoped Admin",
        "admin_password": "Str0ngPassword!"})
    assert tenant.status_code == 201, tenant.text
    token = _login(client, "admin@scoped-tenant.example.com")
    user_id = decode_access_token(token).user_id

    service = client.post("/api/v1/services", headers=_auth(token),
                          json={"code": "OPERATIONS", "name": "Operations"})
    assert service.status_code == 201, service.text
    service_id = service.json()["id"]
    assigned = client.put(f"/api/v1/services/{service_id}/members", headers=_auth(token),
                          json={"user_ids": [str(user_id)]})
    assert assigned.status_code == 200, assigned.text

    scoped_headers = {**_auth(token), "X-Service-ID": service_id}
    created = client.post("/api/v1/folders", headers=scoped_headers,
                          json={"name": "Service folder", "description": "Scoped"})
    assert created.status_code == 201, created.text

    global_view = client.get("/api/v1/folders", headers=_auth(token))
    scoped_view = client.get("/api/v1/folders", headers=scoped_headers)
    assert global_view.status_code == 200, global_view.text
    assert scoped_view.status_code == 200, scoped_view.text
    assert all(item["id"] != created.json()["id"] for item in global_view.json())
    assert any(item["id"] == created.json()["id"] for item in scoped_view.json())


def test_socle_installation_is_idempotent_and_does_not_create_business_data(client, root_token):
    _create_tenant(client, root_token, "socle-installation", "admin@socle-installation.example.com")
    token = _login(client, "admin@socle-installation.example.com")
    service = client.post(
        "/api/v1/services",
        headers=_auth(token),
        json={"code": "GED", "name": "GED"},
    )
    assert service.status_code == 201, service.text
    service_id = service.json()["id"]
    from app.security.crypto import decode_access_token

    user_id = decode_access_token(token).user_id
    assigned = client.put(
        f"/api/v1/services/{service_id}/members",
        headers=_auth(token),
        json={"user_ids": [str(user_id)]},
    )
    assert assigned.status_code == 200, assigned.text
    scoped_headers = {**_auth(token), "X-Service-ID": service_id}

    preview = client.post(
        f"/api/v1/services/{service_id}/socles/ged-generique/preview",
        headers=_auth(token),
    )
    assert preview.status_code == 200, preview.text
    assert preview.json()["conflicts"] == []
    assert preview.json()["missing_dependencies"] == []

    installed = client.post(
        f"/api/v1/services/{service_id}/socles/ged-generique/install",
        headers=_auth(token),
    )
    assert installed.status_code == 200, installed.text
    assert installed.json()["status"] == "completed_with_warnings"
    assert installed.json()["idempotent"] is False

    repeated = client.post(
        f"/api/v1/services/{service_id}/socles/ged-generique/install",
        headers=_auth(token),
    )
    assert repeated.status_code == 200, repeated.text
    assert repeated.json()["idempotent"] is True

    document_types = client.get("/api/v1/document-types", headers=scoped_headers)
    assert document_types.status_code == 200, document_types.text
    correspondence = next(item for item in document_types.json() if item["code"] == "correspondence")
    assert correspondence["is_active"] is True
    assert {field["technical_name"] for field in correspondence["fields"]} == {
        "reference", "direction", "sender", "recipient", "document_date", "confidentiality"
    }

    object_types = client.get("/api/v1/object-types", headers=scoped_headers)
    assert object_types.status_code == 200, object_types.text
    party = next(item for item in object_types.json() if item["code"] == "party")
    assert party["is_active"] is True
    assert {field["technical_name"] for field in party["fields"]} == {
        "party_code", "display_name", "party_type", "country"
    }

def test_all_business_socles_have_complete_typed_metadata_schemas():
    from app.services.socle_installer import _configured_fields, load_manifest

    for code in (
        "administration-finance-pme",
        "cabinet-comptable",
        "transit-transport",
        "rh-paie-formation",
        "ged-generique",
    ):
        manifest, _ = load_manifest(code)
        for collection in ("document_types", "object_types"):
            for item in manifest[collection]:
                fields = _configured_fields(item)
                assert fields is not None, f"{code}:{item['code']} has incomplete field definitions"
                assert {field["technical_name"] for field in fields} == set(item["properties"])
                for field in fields:
                    assert field["display_name"]
                    assert field["data_type"] is not None
                    if field["data_type"].value in {"dropdown", "multi_select"}:
                        assert field["allowed_values"], f"{code}:{item['code']}:{field['technical_name']}"

