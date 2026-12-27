from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from tests.conftest import auth
from tests.test_designer_rules import user


def _doc(client: TestClient, token: str, name: str = "d.txt") -> dict:
    return client.post("/api/v1/documents", headers=auth(token), files={"file": (name, b"contenu", "text/plain")}).json()


def test_reasons_hold_default_view_and_follow_up(client: TestClient, two_tenants: dict) -> None:
    admin = two_tenants["token_a"]
    d1, d2, d3 = _doc(client, admin, "a.txt"), _doc(client, admin, "b.txt"), _doc(client, admin, "c.txt")
    assert client.post(f"/api/v1/documents/{d1['id']}/reject", headers=auth(admin), json={}).status_code == 422
    r = client.post(f"/api/v1/documents/{d1['id']}/reject", headers=auth(admin), json={"reason": "Montant illisible"}).json()
    assert r["status"] == "rejected" and r["status_reason"] == "Montant illisible" and r["follow_up_at"]
    h = client.post(f"/api/v1/documents/{d2['id']}/hold", headers=auth(admin),
                    json={"reason": "En attente du bon de commande", "follow_up_days": 1}).json()
    assert h["on_hold"] and h["status_reason_kind"] == "on_hold" and h["status_reason_by_name"]
    views = client.get("/api/v1/document-views", headers=auth(admin)).json()["views"]
    v = next(x for x in views if x["name"] == "Refusés ou en attente")
    assert v["filters"]["attention"] is True
    ids = {x["id"] for x in client.get("/api/v1/documents", headers=auth(admin), params={"attention": True}).json()["items"]}
    assert ids == {d1["id"], d2["id"]} and d3["id"] not in ids

    # follow-up rule + sweep
    rule = client.put("/api/v1/documents/follow-up-rule", headers=auth(admin), json={
        "rejected_days": 2, "on_hold_days": 1, "repeat_days": 1, "max_reminders": 2}).json()
    assert rule["max_reminders"] == 2
    from app.services.document_service import follow_up_sweep

    out = follow_up_sweep(datetime.now(UTC) + timedelta(days=4))
    assert out["reminded"] >= 2
    notes = client.get("/api/v1/notifications", headers=auth(admin)).json()["items"]
    assert any(n["kind"] == "document_follow_up" and "Relance" in n["title"] for n in notes)
    out2 = follow_up_sweep(datetime.now(UTC) + timedelta(days=6))
    assert out2["escalated"] >= 1  # second and last reminder goes to the admins
    rel = client.post(f"/api/v1/documents/{d2['id']}/release", headers=auth(admin)).json()
    assert not rel["on_hold"] and rel["status_reason"] is None and rel["follow_up_at"] is None


def test_information_requests_and_mail(client: TestClient, two_tenants: dict) -> None:
    admin = two_tenants["token_a"]
    uid, colleague = user(client, admin, "info.req@acme.example.com")
    d = _doc(client, admin, "facture.txt")
    r = client.post(f"/api/v1/documents/{d['id']}/requests", headers=auth(admin), json={
        "to_user_id": uid, "message": "Peux-tu me confirmer le montant ?", "due_in_days": 2}).json()
    assert r["status"] == "open"
    inbox = client.get("/api/v1/requests", headers=auth(colleague)).json()
    assert [x["id"] for x in inbox] == [r["id"]] and inbox[0]["incoming"]
    assert client.post(f"/api/v1/requests/{r['id']}/reply", headers=auth(admin), json={"response": "x"}).status_code == 403
    ans = client.post(f"/api/v1/requests/{r['id']}/reply", headers=auth(colleague), json={"response": "Oui, 1 250 €"}).json()
    assert ans["status"] == "answered"
    assert client.get("/api/v1/requests", headers=auth(colleague)).json() == []
    assert client.get("/api/v1/requests", headers=auth(admin), params={"box": "outbox"}).json()[0]["response"] == "Oui, 1 250 €"

    draft = client.get("/api/v1/documents/mail-draft", headers=auth(admin), params={"ids": d["id"]}).json()
    assert "facture" in draft["subject"].lower() and draft["smtp_configured"] is False
    bad = client.post("/api/v1/documents/send-mail", headers=auth(admin), json={
        "document_ids": [d["id"]], "to": ["pas-un-email"], "subject": "s", "body": "b"})
    assert bad.status_code == 422
    att = client.post("/api/v1/documents/send-mail", headers=auth(admin), json={
        "document_ids": [d["id"]], "to": ["client@example.org"], "subject": "s", "body": "b", "mode": "attachment"})
    assert att.status_code == 409 and att.json()["error"]["code"] == "email_not_configured"
    off = client.post("/api/v1/documents/send-mail", headers=auth(admin), json={
        "document_ids": [d["id"]], "to": ["client@example.org"], "subject": "Votre facture", "body": "Bonjour", "mode": "link"})
    assert off.json()["error"]["code"] == "sharing_disabled"  # sending a link is external sharing: the administrator turns it on
    client.put("/api/v1/shares/settings", headers=auth(admin), json={"external_enabled": True})
    link = client.post("/api/v1/documents/send-mail", headers=auth(admin), json={
        "document_ids": [d["id"]], "to": ["client@example.org"], "subject": "Votre facture", "body": "Bonjour", "mode": "link"}).json()
    assert link["email_status"] == "not_configured" and link["links"][0]["link"].count("/s/") == 1
    hist = client.get(f"/api/v1/documents/{d['id']}/history", headers=auth(admin)).json()
    assert "document.mailed" in {h["action"] for h in hist}


def test_workflow_hold_and_rejection_carry_reasons_and_mail_template(client: TestClient, two_tenants: dict) -> None:
    from tests.test_workflows import my_id

    admin = two_tenants["token_a"]
    d = client.post("/api/v1/workflows/definitions", headers=auth(admin), json={
        "name": "Contrôle", "reject_document": False, "steps": [{
            "name": "Contrôle", "assignee": {"kind": "user", "id": my_id(client, admin)},
            "mail_template": {"subject": "[{workflow}] {title}", "body": "Étape {step} — merci de compléter."}}]}).json()
    doc = _doc(client, admin, "achat.txt")
    client.post(f"/api/v1/documents/{doc['id']}/workflows", headers=auth(admin), json={"definition_id": d["id"]})
    draft = client.get("/api/v1/documents/mail-draft", headers=auth(admin), params={"ids": doc["id"]}).json()
    assert draft["from_template"] and draft["subject"] == f"[Contrôle] {doc['title']}" and "Étape Contrôle" in draft["body"]
    task = client.get("/api/v1/workflows/tasks", headers=auth(admin)).json()[0]
    url = f"/api/v1/workflows/tasks/{task['id']}/decision"
    assert client.post(url, headers=auth(admin), json={"decision": "hold"}).status_code == 422
    client.post(url, headers=auth(admin), json={"decision": "hold", "comment": "Attente devis"})
    got = client.get(f"/api/v1/documents/{doc['id']}", headers=auth(admin)).json()
    assert got["on_hold"] and got["status_reason"] == "Attente devis"
    client.post(url, headers=auth(admin), json={"decision": "reject", "comment": "Devis hors budget"})
    got = client.get(f"/api/v1/documents/{doc['id']}", headers=auth(admin)).json()
    # the document itself is not rejected (reject_document=False) but it shows in "Refusés ou en attente"
    assert got["status"] != "rejected" and got["status_reason_kind"] == "rejected" and not got["on_hold"]
    ids = {x["id"] for x in client.get("/api/v1/documents", headers=auth(admin), params={"attention": True}).json()["items"]}
    assert doc["id"] in ids
