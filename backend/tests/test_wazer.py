"""Wazer audit: factual anomalies on the person's own scope, sorted by severity, never another tenant's documents."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import text

from app.database.session import session_scope
from tests.conftest import auth


def test_wazer_finds_anomalies_in_scope(client: TestClient, two_tenants: dict) -> None:
    a, b = auth(two_tenants["token_a"]), auth(two_tenants["token_b"])
    assert client.post("/api/v1/wazer/audit", headers=a).json()["findings"] == []
    d1 = client.post("/api/v1/documents", headers=a, files={"file": ("x.txt", b"contenu un", "text/plain")}).json()
    d2 = client.post("/api/v1/documents", headers=a, files={"file": ("y.txt", b"contenu deux", "text/plain")}).json()
    client.post(f"/api/v1/documents/{d2['id']}/checkout", headers=a)
    with session_scope(bypass_rls=True) as db:
        db.execute(text("UPDATE documents SET status = 'failed', created_at = :c WHERE id = :i"),
                   {"c": datetime.now(UTC) - timedelta(days=3), "i": d1["id"]})
        db.execute(text("UPDATE documents SET checked_out_at = :t, created_at = :t WHERE id = :i"),
                   {"t": datetime.now(UTC) - timedelta(days=3), "i": d2["id"]})
    r = client.post("/api/v1/wazer/audit", headers=a, params={"ai": "false"}).json()
    codes = [f["code"] for f in r["findings"]]
    assert "processing_failed" in codes and "checkout_overdue" in codes and "unclassified" in codes
    assert [f["severity"] for f in r["findings"]] == sorted((f["severity"] for f in r["findings"]), key={"high": 0, "medium": 1, "low": 2}.get)
    assert r["score"] < 100 and r["summary"].startswith(str(len(r["findings"])))
    failed = next(f for f in r["findings"] if f["code"] == "processing_failed")
    assert failed["documents"][0]["id"] == d1["id"]
    s = client.get("/api/v1/wazer/summary", headers=a).json()
    assert s["total"] == len(codes) and s["by_severity"]["high"] >= 2
    # the other organisation sees none of it
    assert client.post("/api/v1/wazer/audit", headers=b).json()["findings"] == []
