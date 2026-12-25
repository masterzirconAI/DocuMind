"""Templates per type, Victor's writing assistant and protected document types (anti-OCR copy + fingerprint trace)."""
from __future__ import annotations

import io
import json

import httpx
from fastapi.testclient import TestClient
from reportlab.pdfgen import canvas

from app.ai import providers
from tests.conftest import auth


def _pdf(text: str) -> bytes:
    b = io.BytesIO()
    c = canvas.Canvas(b)
    c.drawString(72, 760, text)
    c.showPage()
    c.save()
    return b.getvalue()


def test_templates_writing_protection(client: TestClient, two_tenants: dict) -> None:
    h = auth(two_tenants["token_a"])
    types = {t["code"]: t for t in client.get("/api/v1/document-types", headers=h).json()}
    inv = types["invoice"]
    g = client.get(f"/api/v1/templates/{inv['id']}", headers=h).json()
    assert g["saved"] is False and g["template"]["primary"].startswith("#")
    tpl = {**g["template"], "primary": "#0f766e", "accent": "#334155", "font": "Times"}
    assert client.put(f"/api/v1/templates/{inv['id']}", headers=h, json={**tpl, "primary": "teal"}).status_code == 422
    assert client.put(f"/api/v1/templates/{inv['id']}", headers=h, json=tpl).json()["primary"] == "#0f766e"
    pv = client.get(f"/api/v1/templates/{inv['id']}/preview", headers=h)
    assert pv.status_code == 200 and pv.content[:5] == b"%PDF-"
    lh = client.post(f"/api/v1/templates/{inv['id']}/letterhead", headers=h, files={"file": ("lh.pdf", _pdf("ACME letterhead"), "application/pdf")})
    assert lh.json()["has_letterhead"] and lh.json()["source"] == "uploaded"
    assert client.get(f"/api/v1/templates/{inv['id']}/preview", headers=h).content[:5] == b"%PDF-"
    assert client.put(f"/api/v1/templates/{inv['id']}", headers=auth(two_tenants["token_b"]), json=tpl).status_code in (403, 422)

    # writing assistant
    assert client.post("/api/v1/writing/draft", headers=h, json={"document_type_id": inv["id"], "instructions": "Une facture"}).status_code == 409
    client.post("/api/v1/ai/providers", headers=h, json={"name": "L", "kind": "openai_compatible", "base_url": "http://llm.local/v1", "default_model": "m"})
    field = next((f["technical_name"] for f in inv["fields"] if f["data_type"] == "text"), None)

    def llm(request: httpx.Request) -> httpx.Response:
        prompt = json.loads(request.content)["messages"][1]["content"]
        if "<consignes>" in prompt:
            out = {"title": "Facture de conseil", "body": "# Prestation\nConseil en organisation.\n\n- Atelier\n- **Rapport**",
                   "metadata": {**({field: "Atlas"} if field else {}), "unknown_field": "x"}}
        else:
            out = {"document_type": None, "confidence": 0.1}
        return httpx.Response(200, json={"model": "m", "choices": [{"message": {"content": json.dumps(out)}}], "usage": {"prompt_tokens": 3, "completion_tokens": 3}})
    providers.transport = httpx.MockTransport(llm)
    try:
        d = client.post("/api/v1/writing/draft", headers=h, json={"document_type_id": inv["id"], "instructions": "Facture pour une mission de conseil"}).json()
    finally:
        providers.transport = None
    assert d["title"] == "Facture de conseil" and "unknown_field" not in d["metadata"]
    assert client.post("/api/v1/writing/preview", headers=h, json={**d}).content[:5] == b"%PDF-"
    c = client.post("/api/v1/writing/create", headers=h, json={**d, "tags": ["test"]})
    assert c.status_code == 201, c.text
    doc = client.get(f"/api/v1/documents/{c.json()['id']}", headers=h).json()
    assert doc["document_type"]["id"] == inv["id"] and "rédigé-par-victor" in doc["tags"]

    # protection
    assert client.put(f"/api/v1/protection/types/{inv['id']}", headers=h, json={"anti_ocr": True, "fingerprint": True, "level": "light"}).status_code == 200
    r = client.get(f"/api/v1/documents/{c.json()['id']}/download", headers=h)
    assert r.headers.get("x-document-protected") == "1" and r.content[:5] == b"%PDF-"
    t = client.post("/api/v1/protection/trace", headers=h, files={"file": ("leak.pdf", r.content, "application/pdf")}).json()
    assert t["found"] and t["known"] and t["document"]["id"] == c.json()["id"] and t["user"]["email"]
    stripped = r.content.replace(b"dsfp:", b"xxxx:")
    assert client.post("/api/v1/protection/trace", headers=h, files={"file": ("leak.pdf", stripped, "application/pdf")}).json()["known"]
    assert client.get(f"/api/v1/documents/{c.json()['id']}/download?original=true", headers=h).headers.get("x-document-protected") is None
    assert client.post("/api/v1/protection/trace", headers=h, files={"file": ("x.pdf", _pdf("nothing"), "application/pdf")}).json() == {"found": False}
    client.delete(f"/api/v1/protection/types/{inv['id']}", headers=h)
    assert client.get(f"/api/v1/documents/{c.json()['id']}/download", headers=h).headers.get("x-document-protected") is None
