from __future__ import annotations

from fastapi.testclient import TestClient

from tests.conftest import auth
from tests.test_sharing import doc, token_of
from tests.test_workflows import add_user


def test_binder_existing_or_new(client: TestClient, two_tenants: dict) -> None:
    h = auth(two_tenants["token_a"])
    a, b = doc(client, two_tenants["token_a"], "a.txt"), doc(client, two_tenants["token_a"], "b.txt")
    r = client.post(f"/api/v1/documents/{a}/binder", headers=h, json={"name": "Dossier Client X"}).json()
    assert r == {"binder": "Dossier Client X", "new": True}
    assert client.post(f"/api/v1/documents/{b}/binder", headers=h, json={"name": "Dossier Client X"}).json()["new"] is False
    assert client.get(f"/api/v1/explorer/documents/{a}/dossier", headers=h).json()["binder"]["documents"][0]["id"] == b
    assert client.post(f"/api/v1/documents/{a}/binder", headers=h, json={"name": ""}).json()["binder"] is None


def test_grant_and_remove_a_role_access_to_the_document_type(client: TestClient, two_tenants: dict) -> None:
    admin = two_tenants["token_a"]
    h = auth(admin)
    tid = client.post("/api/v1/document-types", headers=h, json={"code": "rh_secret", "name": "Dossier RH"}).json()["id"]
    d = doc(client, admin, "rh.txt", document_type_id=tid)
    _, reader = add_user(client, admin, "lecteur.rh@acme.example.com", "read_only")
    view = client.get(f"/api/v1/documents/{d}/type-access", headers=h).json()
    ro = next(r for r in view["roles"] if r["code"] == "read_only")
    assert view["document_type"]["name"] == "Dossier RH" and ro["has_access"] and ro["all_types"]
    assert client.get(f"/api/v1/documents/{d}", headers=auth(reader)).status_code == 200
    off = client.put(f"/api/v1/documents/{d}/type-access", headers=h, json={"role_id": ro["id"], "grant": False}).json()
    assert not next(r for r in off["roles"] if r["code"] == "read_only")["has_access"]
    assert client.get(f"/api/v1/documents/{d}", headers=auth(reader)).status_code == 404
    on = client.put(f"/api/v1/documents/{d}/type-access", headers=h, json={"role_id": ro["id"], "grant": True}).json()
    assert next(r for r in on["roles"] if r["code"] == "read_only")["has_access"]
    admin_role = next(r for r in on["roles"] if r["code"] == "tenant_admin")
    assert client.put(f"/api/v1/documents/{d}/type-access", headers=h, json={"role_id": admin_role["id"], "grant": False}).status_code == 422
    assert client.put(f"/api/v1/documents/{d}/type-access", headers=auth(reader), json={"role_id": ro["id"], "grant": True}).status_code == 403


def test_external_recipient_sees_message_keywords_and_can_only_comment(client: TestClient, two_tenants: dict) -> None:
    admin = two_tenants["token_a"]
    h = auth(admin)
    client.put("/api/v1/shares/settings", headers=h, json={"external_enabled": True})
    d = doc(client, admin, "contrat.txt", tags="urgent,client-x")
    share = client.post("/api/v1/shares", headers=h, json={"recipient_email": "partenaire@ext.example.org", "recipient_name": "M. Partenaire",
                                                           "message": "Merci de relire la clause 4.", "document_ids": [d], "allow_download": False}).json()
    token = token_of(share["link"])
    det = client.get(f"/api/v1/public/shares/{token}/documents/{d}/details").json()
    assert det["message"] == "Merci de relire la clause 4." and {"urgent", "client-x"} <= set(det["keywords"]) and det["comments"] == []
    assert det["allow_download"] is False
    c = client.post(f"/api/v1/public/shares/{token}/documents/{d}/comments", json={"body": "Clause 4 : OK pour nous."})
    assert c.status_code == 201 and c.json()["author_name"] == "M. Partenaire"
    assert client.get(f"/api/v1/public/shares/{token}/documents/{d}/details").json()["comments"][0]["body"] == "Clause 4 : OK pour nous."
    assert client.get(f"/api/v1/documents/{d}/external-comments", headers=h).json()[0]["author_email"] == "partenaire@ext.example.org"
    assert client.get(f"/api/v1/public/shares/{token}/documents/{d}/file", params={"download": True}).status_code == 403
    notes = client.get("/api/v1/notifications", headers=h).json()
    items = notes["items"] if isinstance(notes, dict) else notes
    assert any(n["kind"] == "share_comment" for n in items)
