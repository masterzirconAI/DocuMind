from __future__ import annotations

from fastapi.testclient import TestClient

from tests.conftest import auth
from tests.test_documents import text_pdf


def test_explorer_stats_key_metadata_and_dossier(client: TestClient, two_tenants: dict) -> None:
    h = auth(two_tenants["token_a"])
    folder = client.post("/api/v1/folders", headers=h, json={"name": "Factures test"}).json()
    a = client.post("/api/v1/documents", headers=h, data={"folder_id": folder["id"]},
                    files={"file": ("a.pdf", text_pdf(["Facture A"]), "application/pdf")}).json()
    b = client.post("/api/v1/documents", headers=h, files={"file": ("b.pdf", text_pdf(["Bon de commande B"]), "application/pdf")}).json()
    assert client.post(f"/api/v1/documents/{a['id']}/relations", headers=h,
                       json={"target_document_id": b["id"], "relation_type": "related"}).status_code == 201

    stats = client.get("/api/v1/explorer/stats", headers=h, params={"folder_id": folder["id"]}).json()
    assert stats["total"] == 1 and stats["size"] > 0 and sum(stats["by_status"].values()) == 1
    assert client.get("/api/v1/explorer/stats", headers=h).json()["total"] >= 2

    km = client.post("/api/v1/explorer/key-metadata", headers=h, json={"ids": [a["id"], b["id"]]})
    assert km.status_code == 200 and isinstance(km.json(), dict)

    d = client.get(f"/api/v1/explorer/documents/{a['id']}/dossier", headers=h).json()
    assert d["relations"][0]["document"]["id"] == b["id"] and d["relations"][0]["direction"] == "outgoing" and d["count"] >= 1
    # another organisation cannot open it
    assert client.get(f"/api/v1/explorer/documents/{a['id']}/dossier", headers=auth(two_tenants["token_b"])).status_code == 404
