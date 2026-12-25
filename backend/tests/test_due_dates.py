"""Due-date rules per type: computed from a date field or N days after arrival; reminders once; overdue tag."""
from __future__ import annotations

from datetime import date, timedelta

from fastapi.testclient import TestClient

from tests.conftest import auth


def test_due_dates(client: TestClient, two_tenants: dict) -> None:
    h = auth(two_tenants["token_a"])
    inv = {t["code"]: t for t in client.get("/api/v1/document-types", headers=h).json()}["invoice"]
    date_fields = [f["technical_name"] for f in inv["fields"] if f["data_type"] == "date"]
    assert client.put(f"/api/v1/due-dates/rules/{inv['id']}", headers=h, json={"field": "not_a_field"}).status_code == 422
    r = client.put(f"/api/v1/due-dates/rules/{inv['id']}", headers=h, json={"offset_days": 1, "remind_days": [3, 1]})
    assert r.status_code == 200 and r.json()[inv["id"]]["remind_days"] == [3, 1]
    doc = client.post("/api/v1/documents", headers=h, data={"document_type_id": inv["id"]},
                      files={"file": ("f.txt", b"Facture", "text/plain")}).json()["id"]
    up = client.get("/api/v1/due-dates/upcoming", headers=h).json()
    row = next(x for x in up if x["document_id"] == doc)
    assert row["due"] == (date.today() + timedelta(days=1)).isoformat() and not row["overdue"]

    from app.services import due_date_service
    assert due_date_service.sweep()["sent"] >= 1
    assert due_date_service.sweep()["sent"] == 0  # once per reminder
    if date_fields:
        client.put(f"/api/v1/documents/{doc}/metadata", headers=h, json={"values": {date_fields[0]: (date.today() - timedelta(days=2)).isoformat()}})
        client.put(f"/api/v1/due-dates/rules/{inv['id']}", headers=h, json={"field": date_fields[0]})
        due_date_service.sweep()
        d = client.get(f"/api/v1/documents/{doc}", headers=h).json()
        assert "en-retard" in d["tags"]
    notes = client.get("/api/v1/notifications", headers=h).json()
    items = notes["items"] if isinstance(notes, dict) else notes
    assert any("chéance" in n["title"] for n in items)
    assert client.put(f"/api/v1/due-dates/rules/{inv['id']}", headers=auth(two_tenants["token_b"]), json={"offset_days": 3}).status_code in (403, 422)
    assert client.delete(f"/api/v1/due-dates/rules/{inv['id']}", headers=h).json() == {}
