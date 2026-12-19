from __future__ import annotations

from datetime import date, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import update

from tests.conftest import auth


def _type_payload(t: dict, rule: dict | None) -> dict:
    return {k: t[k] for k in ("code", "name", "description", "color", "icon", "requires_validation", "classification_hints",
                              "is_active")} | {"fields": [{k: v for k, v in f.items() if k not in ("position",)} for f in t["fields"]],
                                               "retention_rule": rule}


def test_retention_disposition_and_legal_hold(client: TestClient, two_tenants: dict) -> None:
    admin = two_tenants["token_a"]
    types = client.get("/api/v1/document-types", headers=auth(admin)).json()
    t = next(x for x in types if x["code"] == "contract")
    bad = client.put(f"/api/v1/document-types/{t['id']}", headers=auth(admin), json=_type_payload(t, {"years": 0, "months": 0}))
    assert bad.status_code == 422
    r = client.put(f"/api/v1/document-types/{t['id']}", headers=auth(admin),
                   json=_type_payload(t, {"years": 5, "from": "created", "action": "destroy"}))
    assert r.status_code == 200, r.text and r.json()["retention_rule"]["years"] == 5

    docs = [client.post("/api/v1/documents", headers=auth(admin), data={"document_type_id": t["id"]},
                        files={"file": (f"c{i}.txt", f"contrat {i}".encode(), "text/plain")}).json() for i in range(3)]
    got = client.get(f"/api/v1/documents/{docs[0]['id']}", headers=auth(admin)).json()
    assert got["retention_until"] == (date.today().replace(year=date.today().year + 5)).isoformat()

    # legal hold on doc 2: no trash, no destruction, skipped by disposition
    assert client.post(f"/api/v1/documents/{docs[2]['id']}/legal-hold", headers=auth(admin), json={"reason": "x"}).status_code == 422
    client.post(f"/api/v1/documents/{docs[2]['id']}/legal-hold", headers=auth(admin), json={"reason": "Litige fournisseur 2026-14"})
    assert client.delete(f"/api/v1/documents/{docs[2]['id']}", headers=auth(admin)).json()["error"]["code"] == "legal_hold"

    # term reached for all three (simulate time)
    from app.database.session import session_scope
    from app.models import Document
    from app.services.retention_service import sweep

    with session_scope(bypass_rls=True) as db:
        db.execute(update(Document).where(Document.id.in_([d["id"] for d in docs])).values(retention_until=date.today() - timedelta(days=1)))
    out = sweep()
    assert out["pending_destruction"] == 2  # the held one is frozen
    queue = client.get("/api/v1/retention/queue", headers=auth(admin)).json()["items"]
    assert {q["id"] for q in queue} == {docs[0]["id"], docs[1]["id"]}
    assert any(n["kind"] == "retention" for n in client.get("/api/v1/notifications", headers=auth(admin)).json()["items"])

    # decisions: destroy doc 0, extend doc 1 by 24 months; doc 2 refused while held
    res = client.post("/api/v1/retention/decide", headers=auth(admin), json={"document_ids": [docs[0]["id"], docs[2]["id"]], "decision": "destroy"}).json()
    assert res["done"] == 1 and res["skipped"][0]["reason"] == "legal_hold"
    assert client.get(f"/api/v1/documents/{docs[0]['id']}", headers=auth(admin)).status_code == 404
    client.post("/api/v1/retention/decide", headers=auth(admin), json={"document_ids": [docs[1]["id"]], "decision": "extend", "extend_months": 24})
    d1 = client.get(f"/api/v1/documents/{docs[1]['id']}", headers=auth(admin)).json()
    assert d1["retention_status"] == "extended" and d1["retention_until"] > date.today().isoformat()
    assert client.get("/api/v1/retention/queue", headers=auth(admin)).json()["items"] == []
    # lifting the hold makes deletion possible again; standard users cannot set holds
    from tests.test_designer_rules import user

    _, std = user(client, admin, "rm.user@acme.example.com")
    assert client.post(f"/api/v1/documents/{docs[1]['id']}/legal-hold", headers=auth(std), json={"reason": "abc"}).status_code == 403
    client.delete(f"/api/v1/documents/{docs[2]['id']}/legal-hold", headers=auth(admin))
    assert client.delete(f"/api/v1/documents/{docs[2]['id']}", headers=auth(admin)).status_code == 200
    hist = client.get(f"/api/v1/documents/{docs[2]['id']}/history", headers=auth(admin)).json()
    assert {"document.legal_hold_set", "document.legal_hold_lifted"} <= {h["action"] for h in hist}
