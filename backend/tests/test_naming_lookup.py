"""Lookup to another document type, auto titles and binders, duplicate policy, mailbox review queue."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.database.session import session_scope
from app.models import TenantSetting
from tests.conftest import auth


def test_lookup_naming_and_binders(client: TestClient, two_tenants: dict) -> None:
    admin = auth(two_tenants["token_a"])
    po = client.post("/api/v1/document-types", headers=admin, json={
        "code": "purchase_order", "name": "Bon de commande",
        "fields": [{"technical_name": "po_number", "display_name": "Numéro BC", "data_type": "text"}]}).json()
    bad = client.post("/api/v1/document-types", headers=admin, json={
        "code": "x_type", "name": "X", "fields": [{"technical_name": "ref", "display_name": "Ref", "data_type": "reference",
                                                    "validation_rules": {"document_type_code": "nope"}}]})
    assert bad.status_code == 422
    inv = client.post("/api/v1/document-types", headers=admin, json={
        "code": "supplier_invoice", "name": "Facture fournisseur",
        "title_template": "Facture {number} — {supplier}",
        "binder_rule": {"key_field": "supplier", "name_template": "{supplier} — {year}"},
        "fields": [
            {"technical_name": "number", "display_name": "Numéro", "data_type": "text"},
            {"technical_name": "supplier", "display_name": "Fournisseur", "data_type": "text"},
            {"technical_name": "order", "display_name": "Bon de commande", "data_type": "reference",
             "validation_rules": {"document_type_code": "purchase_order"}}]})
    assert inv.status_code == 201, inv.text
    inv = inv.json()
    assert inv["title_template"].startswith("Facture") and inv["binder_rule"]["key_field"] == "supplier"

    order = client.post("/api/v1/documents", headers=admin, data={"document_type_id": po["id"]},
                        files={"file": ("bc.txt", b"Bon de commande BC-77", "text/plain")}).json()
    other = client.post("/api/v1/documents", headers=admin, files={"file": ("libre.txt", b"note libre", "text/plain")}).json()
    doc = client.post("/api/v1/documents", headers=admin, data={"document_type_id": inv["id"]},
                      files={"file": ("scan001.txt", b"facture atlas", "text/plain")}).json()
    url = f"/api/v1/documents/{doc['id']}/metadata"
    wrong = client.put(url, headers=admin, json={"values": {"order": other["id"]}, "validate_fields": []})
    assert wrong.status_code == 422  # must be a document of type purchase_order
    r = client.put(url, headers=admin, json={"values": {"number": "FA-12", "supplier": "Atlas", "order": order["id"]},
                                             "validate_fields": []})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["title"] == "Facture FA-12 — Atlas"
    assert body["binder"].startswith("Atlas — 20")
    ref = next(m for m in body["metadata"] if m["technical_name"] == "order")
    assert ref["reference_document_type"] == "purchase_order" and ref["display_value"].startswith("Bon de commande")
    binders = client.get("/api/v1/documents/binders/list", headers=admin).json()
    assert binders == [{"binder": body["binder"], "document_type": "Facture fournisseur", "count": 1}]
    assert client.get("/api/v1/documents", headers=admin, params={"binder": body["binder"]}).json()["total"] == 1
    # a manual rename stops the automatic title
    client.patch(f"/api/v1/documents/{doc['id']}", headers=admin, json={"title": "Mon titre"})
    r = client.put(url, headers=admin, json={"values": {"number": "FA-13"}, "validate_fields": []}).json()
    assert r["title"] == "Mon titre"


def test_duplicate_policy(client: TestClient, two_tenants: dict) -> None:
    admin = auth(two_tenants["token_a"])
    first = client.post("/api/v1/documents", headers=admin, files={"file": ("a.txt", b"meme contenu", "text/plain")}).json()
    warn = client.post("/api/v1/documents", headers=admin, files={"file": ("b.txt", b"meme contenu", "text/plain")}).json()
    assert warn["duplicate_of_id"] == first["id"] and warn["sha256"] == first["sha256"]
    with session_scope(bypass_rls=True) as db:
        db.add(TenantSetting(tenant_id=two_tenants["a"]["id"], key="documents.duplicate_policy", value="reject"))
    r = client.post("/api/v1/documents", headers=admin, files={"file": ("c.txt", b"meme contenu", "text/plain")})
    assert r.status_code == 409 and r.json()["error"]["code"] == "duplicate_document"
    assert r.json()["error"]["details"]["existing_id"] == first["id"]
