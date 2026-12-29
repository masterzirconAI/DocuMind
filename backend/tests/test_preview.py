"""Server-side previews: TIFF pages, Word → HTML (sanitised), Excel → tables, PowerPoint → slide text."""
from __future__ import annotations

import io
import shutil
import zipfile

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook
from PIL import Image

from app.services.preview_service import _sanitise_html
from tests.conftest import auth


def _tiff(pages: int = 2) -> bytes:
    frames = [Image.new("RGB", (400 + 10 * i, 300), (255, 255 - 40 * i, 255)) for i in range(pages)]
    buf = io.BytesIO()
    frames[0].save(buf, format="TIFF", save_all=True, append_images=frames[1:], compression="tiff_deflate")
    return buf.getvalue()


def _docx() -> bytes:
    buf = io.BytesIO()
    body = ('<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>Contrat Helios</w:t></w:r></w:p>'
            '<w:p><w:r><w:t>Forfait mensuel : 4 800 EUR &lt;script&gt;</w:t></w:r></w:p>')
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("[Content_Types].xml",
                   '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="xml" ContentType="application/xml"/>'
                   '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
                   '</Types>')
        z.writestr("_rels/.rels",
                   '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
                   '</Relationships>')
        z.writestr("word/document.xml",
                   '<?xml version="1.0"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                   f'<w:body>{body}</w:body></w:document>')
    return buf.getvalue()


def _xlsx() -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Budget"
    ws.append(["Poste", "Montant"])
    ws.append(["Licences", 12000.5])
    ws.append(["<b>Formation</b>", 3500])
    wb.create_sheet("Vide")
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _post(client: TestClient, token: str, name: str, data: bytes, mime: str) -> str:
    r = client.post("/api/v1/documents", headers=auth(token), files={"file": (name, data, mime)})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_previews_for_tiff_word_and_excel(client: TestClient, two_tenants: dict, monkeypatch) -> None:  # noqa: ANN001
    from app.services import preview_service

    monkeypatch.setattr(preview_service, "soffice_path", lambda: None)  # lightweight converters (no LibreOffice)
    ta, tb = two_tenants["token_a"], two_tenants["token_b"]

    tif = _post(client, ta, "scan.tiff", _tiff(2), "image/tiff")
    r = client.get(f"/api/v1/documents/{tif}/preview", headers=auth(ta))
    assert r.status_code == 200, r.text
    assert r.json()["kind"] == "pages" and r.json()["pages"] == 2
    png = client.get(f"/api/v1/documents/{tif}/preview/pages/2", headers=auth(ta))
    assert png.status_code == 200 and png.headers["content-type"] == "image/png"
    assert Image.open(io.BytesIO(png.content)).size == (410, 300)
    assert client.get(f"/api/v1/documents/{tif}/preview/pages/3", headers=auth(ta)).status_code == 404
    # Another tenant cannot reach it.
    assert client.get(f"/api/v1/documents/{tif}/preview", headers=auth(tb)).status_code == 404
    assert client.get(f"/api/v1/documents/{tif}/preview/pages/1", headers=auth(tb)).status_code == 404

    doc = _post(client, ta, "contrat.docx", _docx(),
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    data = client.get(f"/api/v1/documents/{doc}/preview", headers=auth(ta)).json()
    assert data["kind"] == "html"
    assert "<h1>Contrat Helios</h1>" in data["html"]
    assert "&lt;script&gt;" in data["html"] and "<script" not in data["html"]

    xls = _post(client, ta, "budget.xlsx", _xlsx(),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    r = client.get(f"/api/v1/documents/{xls}/preview", headers=auth(ta))
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["kind"] == "sheets" and [s["name"] for s in data["sheets"]] == ["Budget", "Vide"]
    table = data["sheets"][0]["html"]
    assert "Licences" in table and "12 000.5" in table and "&lt;b&gt;Formation" in table
    assert data["sheets"][1]["html"] == ""

    pdf_like = client.get(f"/api/v1/documents/{xls}/preview", headers=auth(ta))  # cached second call
    assert pdf_like.json() == {**data}


def test_html_sanitiser_drops_active_content() -> None:
    dirty = ('<p onclick="x()">a</p><a href="javascript:alert(1)">b</a><a href="https://ok.example">c</a>'
             '<img src="https://track.example/p.gif"><img src="data:image/png;base64,AAA="><script>bad()</script>')
    clean = _sanitise_html(dirty)
    assert "onclick" not in clean and "javascript:" not in clean and "<script" not in clean
    assert 'href="https://ok.example"' in clean and "track.example" not in clean
    assert "data:image/png;base64,AAA=" in clean


@pytest.mark.skipif(not shutil.which("soffice"), reason="LibreOffice not installed")
def test_office_rendered_as_pdf_with_libreoffice(client: TestClient, two_tenants: dict) -> None:
    ta = two_tenants["token_a"]
    doc = _post(client, ta, "contrat-lo.docx", _docx(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    data = client.get(f"/api/v1/documents/{doc}/preview", headers=auth(ta)).json()
    assert data["kind"] == "pdf" and data["pages"] >= 1
    pdf = client.get(f"/api/v1/documents/{doc}/preview/pdf", headers=auth(ta))
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF") and pdf.headers["x-document-id"] == doc
    assert client.get(f"/api/v1/documents/{doc}/preview/pdf", headers=auth(two_tenants["token_b"])).status_code == 404
