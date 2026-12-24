"""Risk management: activation by the admin, business templates, automatic detection, scoring, access."""

from __future__ import annotations

import uuid
from datetime import date, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.database.session import session_scope
from app.models import Document, DocumentMetadataValue, MetadataDefinition
from tests.conftest import auth, login
from tests.test_pilot import add_user
from tests.test_reports import _doc


def _set_meta(doc_id: str, values: dict[str, object]) -> None:
    with session_scope(bypass_rls=True) as db:
        d = db.get(Document, uuid.UUID(doc_id))
        assert d is not None
        defs = {m.technical_name: m for m in db.scalars(select(MetadataDefinition).where(MetadataDefinition.document_type_id == d.document_type_id))}
        for k, v in values.items():
            db.add(DocumentMetadataValue(tenant_id=d.tenant_id, document_id=d.id, definition_id=defs[k].id, value=v))


def test_risk_module_lifecycle(client: TestClient, two_tenants: dict) -> None:
    admin = auth(two_tenants["token_a"])
    add_user(client, two_tenants["token_a"], "r1@acme.example.com")
    member = auth(login(client, "r1@acme.example.com")["access_token"])

    # Disabled by default: config readable, register closed.
    cfg = client.get("/api/v1/risks/config", headers=member).json()
    assert cfg["enabled"] is False and cfg["can_administer"] is False and cfg["can_read"] is True
    assert client.get("/api/v1/risks/summary", headers=admin).json()["error"]["code"] == "risk_module_disabled"
    cat = client.get("/api/v1/risks/catalog", headers=member).json()
    assert {"ged", "finance", "accounting", "hr", "transport"} <= {t["code"] for t in cat["templates"]}

    # Business data: one overdue supplier invoice of 1 200 € and one due in 10 days.
    t = client.post("/api/v1/document-types", headers=admin, json={"code": "facture_fournisseur", "name": "Facture fournisseur", "fields": [
        {"technical_name": "date_echeance", "display_name": "Échéance", "data_type": "date"},
        {"technical_name": "montant_ttc", "display_name": "Montant TTC", "data_type": "currency"}]}).json()
    late = _doc(client, two_tenants["token_a"], "f-late.txt", t["id"])
    soon = _doc(client, two_tenants["token_a"], "f-soon.txt", t["id"])
    _set_meta(late["id"], {"date_echeance": (date.today() - timedelta(days=12)).isoformat(), "montant_ttc": 1200})
    _set_meta(soon["id"], {"date_echeance": (date.today() + timedelta(days=10)).isoformat(), "montant_ttc": 300})

    # Only the administrator activates the module and picks business templates.
    body = {"enabled": True, "templates": ["ged", "finance"], "thresholds": {"moderate": 5, "high": 10, "critical": 15},
            "scenarios": {"fin.invoices_overdue": {"enabled": True, "impact": 4, "params": {"amount_pct": 10}}}}
    assert client.put("/api/v1/risks/config", headers=member, json=body).status_code == 403
    bad = client.put("/api/v1/risks/config", headers=admin, json={**body, "thresholds": {"moderate": 12, "high": 10, "critical": 15}})
    assert bad.json()["error"]["code"] == "risk_thresholds_order"
    assert client.put("/api/v1/risks/config", headers=admin, json={**body, "scenarios": {"fin.invoices_overdue": {"params": {"sql": 1}}}}).status_code == 422
    r = client.put("/api/v1/risks/config", headers=admin, json=body)
    assert r.status_code == 200, r.text
    assert r.json()["evaluation"]["created"] >= 1

    risks = client.get("/api/v1/risks", headers=member, params={"status": "active"}).json()["items"]
    inv = next(x for x in risks if x["scenario_code"] == "fin.invoices_overdue")
    # 1 overdue invoice → probability 2, impact overridden to 4 → score 8, moderate; exposure 40 € + 10 % of 1 200 €
    assert (inv["count"], inv["probability"], inv["impact"], inv["score"], inv["level"]) == (1, 2, 4, 8, "moderate")
    assert inv["exposure"] == 160.0 and inv["category_name"] == "Délais de paiement"
    det = client.get(f"/api/v1/risks/{inv['id']}", headers=member).json()
    assert det["evidence"]["items"][0]["document_id"] == late["id"] and "échu depuis 12 j" in det["evidence"]["items"][0]["detail"]
    assert det["scenario"]["template_name"] == "Administration & Finance PME" and det["history"][0]["action"] == "detected"

    # Users with risk:manage treat it; probability of a detected risk follows the analysis.
    assert client.patch(f"/api/v1/risks/{inv['id']}", headers=member, json={"status": "treating"}).status_code == 403
    assert client.patch(f"/api/v1/risks/{inv['id']}", headers=admin, json={"probability": 5}).json()["error"]["code"] == "risk_auto_locked"
    up = client.patch(f"/api/v1/risks/{inv['id']}", headers=admin, json={
        "status": "treating", "residual_probability": 1, "residual_impact": 3, "treatment": "Paiement programmé", "note": "Validé en comité"}).json()
    assert up["status"] == "treating" and up["residual_score"] == 3

    # Manual risk in a template category; unknown categories refused.
    m = client.post("/api/v1/risks", headers=admin, json={"title": "Départ du comptable unique", "category": "cash", "probability": 3, "impact": 5})
    assert m.status_code == 201 and m.json()["level"] == "critical" and m.json()["reference"].startswith("R-")
    assert client.post("/api/v1/risks", headers=admin, json={"title": "Xyz", "category": "nope", "probability": 1, "impact": 1}).status_code == 422

    summary = client.get("/api/v1/risks/summary", headers=member).json()
    assert summary["by_level"]["critical"] == 1 and summary["heatmap"][4][2] == 1 and summary["exposure"] >= 160
    assert summary["trend"] and summary["trend"][-1]["open"] >= 2

    # The invoice gets paid (archived): next analysis closes the detected risk automatically.
    with session_scope(bypass_rls=True) as db:
        from app.models.ged import DocumentStatus
        d = db.get(Document, uuid.UUID(late["id"]))
        assert d is not None
        d.status = DocumentStatus.archived
    assert client.post("/api/v1/risks/evaluate", headers=admin).json()["resolved"] >= 1
    assert client.get(f"/api/v1/risks/{inv['id']}", headers=admin).json()["status"] == "closed"

    # Other organisation: module off, and never sees these risks.
    other = auth(two_tenants["token_b"])
    assert client.get(f"/api/v1/risks/{inv['id']}", headers=other).status_code == 403
