"""Smart upload: duplicate check before upload, content checksum after OCR, metadata discovery and import."""
from __future__ import annotations

import hashlib

from fastapi.testclient import TestClient

from tests.conftest import auth
from tests.test_documents import text_pdf

LINES = ["FACTURE", "Numéro de facture : F-2026-0042", "Date de facture : 12/03/2026", "Fournisseur : Atlas SARL",
         "Montant TTC : 1 250,00 €", "Référence client : CL-778", "Conditions de paiement : 30 jours fin de mois",
         "Merci de votre confiance, cette facture est payable par virement bancaire sur le compte indiqué ci-dessous."]


def test_duplicates_checksums_and_discovery(client: TestClient, two_tenants: dict) -> None:
    h = auth(two_tenants["token_a"])
    pdf = text_pdf(LINES)
    sha = hashlib.sha256(pdf).hexdigest()
    assert client.post("/api/v1/documents/duplicates", headers=h, json={"hashes": [sha]}).json() == {}

    types = {t["code"]: t for t in client.get("/api/v1/document-types", headers=h).json()}
    inv = types["invoice"]
    doc = client.post("/api/v1/documents", headers=h, data={"document_type_id": inv["id"]},
                      files={"file": ("facture.pdf", pdf, "application/pdf")}).json()["id"]
    dup = client.post("/api/v1/documents/duplicates", headers=h, json={"hashes": [sha]}).json()
    assert dup[sha]["visible"][0]["id"] == doc
    # another organisation does not see it
    assert client.post("/api/v1/documents/duplicates", headers=auth(two_tenants["token_b"]), json={"hashes": [sha]}).json() == {}

    out = client.get(f"/api/v1/documents/{doc}/metadata-discovery", headers=h).json()
    assert out["checksums"]["file_sha256"] == sha and out["checksums"]["content_sha256"]
    assert out["found"] >= 5
    labels = {f["technical_name"] for f in out["extra"]} | {f["technical_name"] for f in out["matched"]}
    assert "conditions_de_paiement" in labels and "reference_client" in labels
    extra = [f["technical_name"] for f in out["extra"]]
    assert out["can_import"]

    r = client.post(f"/api/v1/documents/{doc}/metadata-discovery/import", headers=h, json={"fields": ["reference_client"]})
    assert r.status_code == 200, r.text
    assert r.json()["added"] == ["Référence client"]
    t = next(x for x in client.get("/api/v1/document-types", headers=h).json() if x["id"] == inv["id"])
    assert "reference_client" in {f["technical_name"] for f in t["fields"]}
    again = client.get(f"/api/v1/documents/{doc}/metadata-discovery", headers=h).json()
    assert "reference_client" not in [f["technical_name"] for f in again["extra"]]
    assert len(again["extra"]) == len(extra) - 1

    # the same text in another file (e.g. re-scan, different bytes) is flagged as a duplicate by content
    other = client.post("/api/v1/documents", headers=h, files={"file": ("copie.pdf", text_pdf([*LINES, " "]) + b"\n", "application/pdf")}).json()["id"]
    d = client.get(f"/api/v1/documents/{other}", headers=h).json()
    assert d["duplicate_of_id"] == doc
