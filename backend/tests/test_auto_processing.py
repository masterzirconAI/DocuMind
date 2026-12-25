"""Auto-processing: held documents wait, members process them on request or automatically."""
from __future__ import annotations

from fastapi.testclient import TestClient

from tests.conftest import auth
from tests.test_documents import text_pdf


def _upload(client: TestClient, h: dict, name: str) -> str:
    r = client.post("/api/v1/documents", headers=h,
                    files={"file": (name.replace(".txt", ".pdf"), text_pdf([f"Facture fournisseur {name}", "Montant 100 EUR"]), "application/pdf")})
    assert r.status_code == 201, r.text
    return str(r.json()["id"])


def test_option_off_by_default_changes_nothing(client: TestClient, two_tenants: dict) -> None:
    h = auth(two_tenants["token_a"])
    st = client.get("/api/v1/auto-processing/status", headers=h).json()
    assert st["enabled"] is False and st["pending"] == 0
    doc = _upload(client, h, "off.txt")
    assert client.get(f"/api/v1/documents/{doc}", headers=h).json()["status"] != "uploaded"


def test_hold_then_process_and_personal_autotraitement(client: TestClient, two_tenants: dict) -> None:
    h = auth(two_tenants["token_a"])
    r = client.put("/api/v1/auto-processing/config", headers=h, json={"enabled": True, "delay_hours": 4})
    assert r.status_code == 200 and r.json()["enabled"] is True and r.json()["delay_hours"] == 4

    doc = _upload(client, h, "held.txt")
    d = client.get(f"/api/v1/documents/{doc}", headers=h).json()
    assert d["status"] == "uploaded"
    jobs = {j["step"]: j for j in client.get(f"/api/v1/documents/{doc}/jobs", headers=h).json()}
    assert jobs["text_extraction"]["status"] == "completed"  # OCR at intake by default
    assert jobs["classification"]["status"] == "pending"
    st = client.get("/api/v1/auto-processing/status", headers=h).json()
    assert st["pending"] >= 1 and st["pending_mine"] >= 1
    ids = [x["id"] for x in client.get("/api/v1/auto-processing/pending", headers=h).json()["items"]]
    assert doc in ids
    basket = client.get("/api/v1/workspace/baskets/pending_processing/documents", headers=h).json()
    assert doc in [x["id"] for x in basket["items"]]
    assert client.get("/api/v1/workspace/queues", headers=h).json()["baskets"]["pending_processing"] >= 1

    # the other tenant sees nothing
    hb = auth(two_tenants["token_b"])
    assert doc not in [x["id"] for x in client.get("/api/v1/auto-processing/pending", headers=hb).json()["items"]]
    assert client.post("/api/v1/auto-processing/process", headers=hb, json={"ids": [doc]}).json()["released"] == 0

    r = client.post("/api/v1/auto-processing/process", headers=h, json={"ids": [doc]})
    assert r.json()["released"] == 1
    d = client.get(f"/api/v1/documents/{doc}", headers=h).json()
    assert d["status"] != "uploaded"
    jobs = {j["step"]: j for j in client.get(f"/api/v1/documents/{doc}/jobs", headers=h).json()}
    assert jobs["intake"]["status"] == "completed" and jobs["publication"]["status"] == "completed"
    assert doc not in [x["id"] for x in client.get("/api/v1/auto-processing/pending", headers=h).json()["items"]]

    # personal autotraitement: my documents run straight through; turning it on processes what waits
    held2 = _upload(client, h, "held2.txt")
    assert client.get(f"/api/v1/documents/{held2}", headers=h).json()["status"] == "uploaded"
    r = client.put("/api/v1/auto-processing/me", headers=h, json={"enabled": True, "process_pending": True})
    assert r.json()["released"] >= 1
    assert client.get(f"/api/v1/documents/{held2}", headers=h).json()["status"] != "uploaded"
    direct = _upload(client, h, "direct.txt")
    assert client.get(f"/api/v1/documents/{direct}", headers=h).json()["status"] != "uploaded"

    # OCR only when processed
    client.put("/api/v1/auto-processing/me", headers=h, json={"enabled": False})
    client.put("/api/v1/auto-processing/config", headers=h, json={"ocr_at_intake": False})
    late = _upload(client, h, "late.txt")
    jobs = {j["step"]: j for j in client.get(f"/api/v1/documents/{late}/jobs", headers=h).json()}
    assert jobs["text_extraction"]["status"] == "pending"
    client.post("/api/v1/auto-processing/process", headers=h, json={"all_pending": True})
    jobs = {j["step"]: j for j in client.get(f"/api/v1/documents/{late}/jobs", headers=h).json()}
    assert jobs["text_extraction"]["status"] == "completed"

    # members cannot turn on autotraitement when the admin forbids it
    client.put("/api/v1/auto-processing/config", headers=h, json={"allow_user_toggle": False, "enabled": False})
    assert client.put("/api/v1/auto-processing/me", headers=h, json={"enabled": True}).status_code == 403
