"""Viewer side: key words of a document; concatenation with existing documents or an uploaded file."""
from __future__ import annotations

import io

from fastapi.testclient import TestClient
from PIL import Image
from pypdf import PdfReader
from reportlab.pdfgen import canvas

from app.database.session import session_scope
from app.models import Document
from tests.conftest import auth


def _pdf(text: str, pages: int = 1) -> bytes:
    out = io.BytesIO()
    c = canvas.Canvas(out)
    for i in range(pages):
        c.drawString(72, 720, f"{text} page {i + 1}")
        c.showPage()
    c.save()
    return out.getvalue()


def _png() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (300, 200), "white").save(out, "PNG")
    return out.getvalue()


def test_keywords_and_concatenation(client: TestClient, two_tenants: dict) -> None:
    admin, other = auth(two_tenants["token_a"]), auth(two_tenants["token_b"])
    a = client.post("/api/v1/documents", headers=admin, files={"file": ("contrat.pdf", _pdf("Contrat", 2), "application/pdf")},
                    data={"tags": "client,helios"}).json()
    b = client.post("/api/v1/documents", headers=admin, files={"file": ("annexe.pdf", _pdf("Annexe tarifaire", 3), "application/pdf")}).json()
    with session_scope(bypass_rls=True) as db:
        db.get(Document, __import__("uuid").UUID(a["id"])).content_text = (
            "Révision des prix annuelle. La révision des prix suit l'indice Syntec. Maintenance applicative, "
            "maintenance corrective et maintenance évolutive. Révision des prix plafonnée.")
    k = client.get(f"/api/v1/documents/{a['id']}/keywords", headers=admin).json()
    terms = [x["term"] for x in k["keywords"]]
    assert k["tags"] == ["client", "helios"] and "maintenance" in terms and "révision prix" in terms and "des" not in terms
    assert client.get(f"/api/v1/documents/{a['id']}/keywords", headers=other).status_code == 404

    # existing document appended at the end, then an uploaded image at the start
    r = client.post(f"/api/v1/documents/{a['id']}/concatenate", headers=admin, data={"document_ids": b["id"]})
    assert r.status_code == 200, r.text
    assert r.json()["current_version"] == 2 and r.json()["mime_type"] == "application/pdf"
    pdf = client.get(f"/api/v1/documents/{a['id']}/download", headers=admin).content
    assert len(PdfReader(io.BytesIO(pdf)).pages) == 5
    r = client.post(f"/api/v1/documents/{a['id']}/concatenate", headers=admin, data={"position": "start"},
                    files={"file": ("scan.png", _png(), "image/png")})
    assert r.status_code == 200, r.text
    pdf = client.get(f"/api/v1/documents/{a['id']}/download", headers=admin).content
    assert len(PdfReader(io.BytesIO(pdf)).pages) == 6
    versions = client.get(f"/api/v1/documents/{a['id']}/versions", headers=admin).json()
    assert [v["version_number"] for v in versions] == [3, 2, 1] and versions[1]["change_reason"] == "merge"
    rel = client.get(f"/api/v1/documents/{a['id']}/relations", headers=admin).json()
    assert any(x["relation_type"] == "merged_from" and x["document"]["id"] == b["id"] for x in rel)
    # the source document is untouched; nothing to merge / foreign document refused
    assert client.get(f"/api/v1/documents/{b['id']}", headers=admin).json()["current_version"] == 1
    assert client.post(f"/api/v1/documents/{a['id']}/concatenate", headers=admin, data={}).json()["error"]["code"] == "nothing_to_merge"
    c = client.post("/api/v1/documents", headers=other, files={"file": ("x.pdf", _pdf("X"), "application/pdf")}).json()
    assert client.post(f"/api/v1/documents/{a['id']}/concatenate", headers=admin, data={"document_ids": c["id"]}).json()["error"]["code"] == "source_not_found"
