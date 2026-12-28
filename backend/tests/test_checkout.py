"""Check-out / check-in (UI and API), built-in filters, 48 h alerts to the participants, version history."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import text

from app.database.session import session_scope
from tests.conftest import auth
from tests.test_designer_rules import user


def test_checkout_alerts_and_versions(client: TestClient, two_tenants: dict) -> None:
    admin = two_tenants["token_a"]
    m_id, member = user(client, admin, "redac@acme.example.com", "department_admin")
    k = client.post("/api/v1/integrations/api-keys", headers=auth(admin), json={"name": "ERP", "scopes": [
        "document:read", "document:create", "document:update"]}).json()["key"]
    key = auth(k)
    out = client.post("/api/v1/ingest/documents", headers=key, files={"file": ("contrat.txt", b"Contrat v1", "text/plain")},
                      data={"external_id": "CRM-9"}).json()
    doc_id = out["id"]
    # API: check-out by external id, the document is locked for the others
    st = client.post("/api/v1/ingest/documents/CRM-9/checkout", headers=key).json()
    assert st["checked_out"] and not st["checkout_overdue"]
    assert client.post(f"/api/v1/documents/{doc_id}/versions", headers=auth(member),
                       files={"file": ("x.txt", b"autre", "text/plain")}).status_code == 409
    # built-in technical filter
    listed = client.get("/api/v1/documents", headers=auth(admin), params={"checked_out": "any"}).json()
    assert [d["id"] for d in listed["items"]] == [doc_id]
    assert client.get("/api/v1/documents", headers=auth(admin), params={"checked_out": "overdue"}).json()["total"] == 0
    assert client.get("/api/v1/documents", headers=auth(member), params={"checked_out": "mine"}).json()["total"] == 0
    # 50 hours later: overdue, alert for the creator (holder) — not for someone who does not take part
    with session_scope(bypass_rls=True) as db:
        db.execute(text("UPDATE documents SET checked_out_at = :t WHERE id = :i"),
                   {"t": datetime.now(UTC) - timedelta(hours=50), "i": doc_id})
    s = client.get("/api/v1/checkouts", headers=auth(admin)).json()
    assert s["alert_hours"] == 48 and s["overdue"] == 1 and s["alerts"][0]["id"] == doc_id and s["alerts"][0]["hours"] >= 49
    assert client.get("/api/v1/checkouts", headers=auth(member)).json()["alerts"] == []
    assert client.get("/api/v1/documents", headers=auth(admin), params={"checked_out": "overdue"}).json()["total"] == 1
    # a participant (open discussion on the document) gets the alert too; one notification per day
    assert client.post("/api/v1/discussions", headers=auth(admin), json={"target_type": "document", "target_ref": doc_id,
                       "title": "Relecture", "message": "À relire", "participants": [m_id]}).status_code == 201
    assert client.get("/api/v1/checkouts", headers=auth(member)).json()["alerts_count"] == 1
    from app.services.checkout_service import sweep

    assert sweep()["notified"] == 2
    assert sweep()["notified"] == 0
    notes = client.get("/api/v1/notifications", headers=auth(member)).json()
    items = notes["items"] if isinstance(notes, dict) else notes
    assert any(n["kind"] == "checkout_overdue" for n in items)
    # admin changes the delay
    assert client.put("/api/v1/checkouts/settings", headers=auth(member), json={"alert_hours": 72}).status_code == 403
    assert client.put("/api/v1/checkouts/settings", headers=auth(admin), json={"alert_hours": 72}).json()["alert_hours"] == 72
    assert client.get("/api/v1/checkouts", headers=auth(admin)).json()["overdue"] == 0
    # check-in with the modified file → version 2, lock released
    st = client.post("/api/v1/ingest/documents/CRM-9/checkin", headers=key, files={"file": ("contrat.txt", b"Contrat v2", "text/plain")},
                     data={"comment": "Clause 4 corrigée"}).json()
    assert st["version"] == 2 and not st["checked_out"]
    hist = client.get("/api/v1/ingest/documents/CRM-9", headers=key).json()["versions"]
    assert [v["version"] for v in hist] == [2, 1] and hist[0]["comment"] == "Clause 4 corrigée"
    versions = client.get(f"/api/v1/documents/{doc_id}/versions", headers=auth(member)).json()
    assert versions[0]["is_current"] and versions[0]["author_name"] and not versions[1]["is_current"]
    # UI check-in without file
    assert client.post(f"/api/v1/documents/{doc_id}/checkout", headers=auth(member)).status_code == 200
    assert client.post(f"/api/v1/documents/{doc_id}/checkin", headers=auth(member)).json()["checked_out_by"] is None


def test_guid_trace_and_trash_two_months(client: TestClient, two_tenants: dict) -> None:
    from app.services.document_service import purge_expired_trash
    from app.storage.base import key_metadata

    admin = two_tenants["token_a"]
    d = client.post("/api/v1/documents", headers=auth(admin), files={"file": ("note.txt", b"Note interne", "text/plain")}).json()
    # the GUID finds the document, and every stored object carries it
    found = client.get("/api/v1/documents", headers=auth(admin), params={"q": d["id"]}).json()
    assert [x["id"] for x in found["items"]] == [d["id"]]
    with session_scope(bypass_rls=True) as db:
        key = db.execute(text("SELECT storage_path FROM documents WHERE id = :i"), {"i": d["id"]}).scalar()
    assert d["id"] in key and key_metadata(key)["doctasens-document-id"] == d["id"]
    r = client.get(f"/api/v1/documents/{d['id']}/download", headers=auth(admin))
    assert r.headers["x-document-id"] == d["id"]
    # trash: restorable for 60 days at least, even if the organisation asked for less
    assert client.get("/api/v1/documents/trash/settings", headers=auth(admin)).json()["retention_days"] == 60
    assert client.delete(f"/api/v1/documents/{d['id']}", headers=auth(admin)).status_code == 200
    with session_scope(bypass_rls=True) as db:
        db.execute(text("UPDATE tenant_settings SET value = '10' WHERE key = 'documents.retention_days_trash'"))
        db.execute(text("UPDATE documents SET deleted_at = :t WHERE id = :i"), {"t": datetime.now(UTC) - timedelta(days=45), "i": d["id"]})
    purge_expired_trash()
    assert client.post(f"/api/v1/documents/{d['id']}/restore", headers=auth(admin)).status_code == 200
    assert client.delete(f"/api/v1/documents/{d['id']}", headers=auth(admin)).status_code == 200
    with session_scope(bypass_rls=True) as db:
        db.execute(text("UPDATE documents SET deleted_at = :t WHERE id = :i"), {"t": datetime.now(UTC) - timedelta(days=61), "i": d["id"]})
    assert purge_expired_trash()["documents"] >= 1
    assert client.post(f"/api/v1/documents/{d['id']}/restore", headers=auth(admin)).status_code == 404
