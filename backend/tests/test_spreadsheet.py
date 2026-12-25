"""Spreadsheets: tables read, best référentiel suggested, rows matched to existing references, import + links."""
from __future__ import annotations

import io

from fastapi.testclient import TestClient
from openpyxl import Workbook

from tests.conftest import auth


def _xlsx() -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Fournisseurs"
    ws.append(["Liste des fournisseurs 2026"])
    ws.append(["Code fournisseur", "Raison sociale", "Ville", "Montant annuel"])
    ws.append(["FRN-001", "Atlas SARL", "Casablanca", 12000])
    ws.append(["FRN-777", "Nouveau Fournisseur", "Tanger", 800.5])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_spreadsheet_analysis_and_import(client: TestClient, two_tenants: dict) -> None:
    h = auth(two_tenants["token_a"])
    supplier = {t["code"]: t for t in client.get("/api/v1/object-types", headers=h).json()}["supplier"]
    r = client.post("/api/v1/objects", headers=h, json={"object_type_id": supplier["id"], "code": "FRN-001", "name": "Atlas SARL", "attributes": {}})
    assert r.status_code in (200, 201), r.text
    doc = client.post("/api/v1/documents", headers=h, files={"file": ("fournisseurs.xlsx", _xlsx(),
                      "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")}).json()["id"]
    a = client.get(f"/api/v1/documents/{doc}/spreadsheet-analysis", headers=h).json()
    sheet = a["sheets"][0]
    assert sheet["header_row"] == 2 and sheet["row_count"] == 2
    assert sheet["types"]["Montant annuel"] == "number"
    assert sheet["suggestion"]["object_type"] == supplier["name"]
    mapping = sheet["suggestion"]["mapping"]
    assert mapping["Code fournisseur"] == "code" and mapping["Raison sociale"] == "name"
    assert sheet["matched"] == 1 and sheet["matches"][0]["code"] == "FRN-001" and sheet["new"] == 1

    out = client.post(f"/api/v1/documents/{doc}/spreadsheet-import", headers=h, json={
        "sheet": "Fournisseurs", "object_type_id": supplier["id"], "mapping": mapping, "link": True}).json()
    assert out["created"] == 1 and out["linked"] == 2, out
    codes = {o["code"] for o in (lambda x: x["items"] if isinstance(x, dict) else x)(
        client.get(f"/api/v1/objects?object_type_id={supplier['id']}", headers=h).json())}
    assert "FRN-777" in codes
    links = client.get(f"/api/v1/documents/{doc}/objects", headers=h)
    assert links.status_code == 200 and len(links.json()) == 2
