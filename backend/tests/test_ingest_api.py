"""Ingestion API with an API key: schema, référentiel upsert, document + type + metadata + references in one call."""
from __future__ import annotations

import json

from fastapi.testclient import TestClient

from tests.conftest import auth


def test_ingest_api(client: TestClient, two_tenants: dict) -> None:
    admin = two_tenants["token_a"]
    ot = client.post("/api/v1/object-types", headers=auth(admin), json={"code": "fournisseur", "name": "Fournisseur",
                                                                        "fields": [{"technical_name": "ville", "display_name": "Ville", "data_type": "text"}]})
    assert ot.status_code == 201, ot.text
    dt = client.post("/api/v1/document-types", headers=auth(admin), json={"code": "facture_fournisseur", "name": "Facture fournisseur", "fields": [
        {"technical_name": "numero", "display_name": "Numéro", "data_type": "text"},
        {"technical_name": "montant_ttc", "display_name": "Montant TTC", "data_type": "currency"}]})
    assert dt.status_code == 201, dt.text
    k = client.post("/api/v1/integrations/api-keys", headers=auth(admin), json={"name": "ERP", "scopes": [
        "document:read", "document:create", "document:update", "business_object:create", "business_object:update", "folder:create"]})
    assert k.status_code == 201, k.text
    key = auth(k.json()["key"])

    s = client.get("/api/v1/ingest/schema", headers=key).json()
    assert any(t["code"] == "facture_fournisseur" for t in s["document_types"]) and any(o["code"] == "fournisseur" for o in s["reference_types"])

    r = client.post("/api/v1/ingest/references", headers=key, json={"type": "fournisseur", "items": [
        {"reference": "F001", "name": "Atlas", "attributes": {"ville": "Lyon"}}, {"reference": "F002", "name": "Beta"}]}).json()
    assert [x["action"] for x in r["results"]] == ["created", "created"] and not r["errors"]
    r = client.post("/api/v1/ingest/references", headers=key, json={"type": "fournisseur", "items": [{"reference": "F001", "name": "Atlas SA"}]}).json()
    assert r["results"][0]["action"] == "updated"
    assert client.post("/api/v1/ingest/references", headers=key, json={"type": "inconnu", "items": [{"reference": "x", "name": "x"}]}).status_code == 404

    files = {"file": ("facture.txt", b"Facture F-2026-77 Atlas 1 200 EUR", "text/plain")}
    data = {"type": "facture_fournisseur", "folder": "Comptabilité/Factures fournisseurs", "external_id": "ERP-77",
            "metadata": json.dumps({"numero": "F-2026-77", "montant_ttc": "1200"}),
            "references": json.dumps([{"type": "fournisseur", "reference": "F001"}, {"type": "fournisseur", "reference": "F003", "name": "Gamma"}])}
    d = client.post("/api/v1/ingest/documents", headers=key, files=files, data=data)
    assert d.status_code == 201, d.text
    out = d.json()
    assert out["type"] == "facture_fournisseur" and len(out["references"]) == 2 and out["folder_id"]
    doc = client.get(f"/api/v1/documents/{out['id']}", headers=auth(admin)).json()
    assert "ext:erp-77" in [t.lower() for t in doc["tags"]]
    values = {m["technical_name"]: m["value"] for m in doc["metadata"]}
    assert values["numero"] == "F-2026-77"
    assert any(o["code"] == "F003" for o in client.get("/api/v1/objects", headers=auth(admin)).json()["items"])
    # errors are explicit and nothing is created
    bad = client.post("/api/v1/ingest/documents", headers=key, files={"file": ("x.txt", b"x", "text/plain")},
                      data={"type": "facture_fournisseur", "metadata": json.dumps({"inconnu": "1"})})
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "unknown_fields"
    bad = client.post("/api/v1/ingest/documents", headers=key, files={"file": ("x.txt", b"x", "text/plain")},
                      data={"references": json.dumps([{"type": "fournisseur", "reference": "NOPE"}])})
    assert bad.status_code == 404 and bad.json()["error"]["code"] == "unknown_reference"
    # without a type: accepted, the pipeline classifies it
    assert client.post("/api/v1/ingest/documents", headers=key, files={"file": ("y.txt", b"Contrat", "text/plain")}).json()["type"] is None
    # another organisation's key does not see these codes
    kb = client.post("/api/v1/integrations/api-keys", headers=auth(two_tenants["token_b"]), json={"name": "x", "scopes": ["document:create", "document:read"]}).json()["key"]
    assert client.post("/api/v1/ingest/documents", headers=auth(kb), files={"file": ("z.txt", b"z", "text/plain")},
                       data={"type": "facture_fournisseur"}).status_code == 404
