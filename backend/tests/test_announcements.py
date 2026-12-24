"""Announcements: audience resolution, pop-up inbox, required answers, author follow-up, permissions, isolation."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.conftest import auth, login
from tests.test_pilot import add_user


def test_announcement_lifecycle(client: TestClient, two_tenants: dict) -> None:
    admin = auth(two_tenants["token_a"])
    u1 = add_user(client, two_tenants["token_a"], "u1@acme.example.com")
    u2 = add_user(client, two_tenants["token_a"], "u2@acme.example.com")
    add_user(client, two_tenants["token_a"], "u3@acme.example.com")
    g = client.post("/api/v1/groups", headers=admin, json={"name": "Compta", "member_ids": [u2]})
    assert g.status_code in (200, 201), g.text
    t1 = auth(login(client, "u1@acme.example.com")["access_token"])
    t2 = auth(login(client, "u2@acme.example.com")["access_token"])
    t3 = auth(login(client, "u3@acme.example.com")["access_token"])

    # A standard member sees the directory, may address people and groups but not the whole organisation.
    d = client.get("/api/v1/announcements/audience", headers=t1).json()
    assert d["can_address_all"] is False and "u1@acme.example.com" not in {x["email"] for x in d["users"]}
    r = client.post("/api/v1/announcements", headers=t1, json={"title": "Coupure", "body": "Serveur en panne", "audience": {"all": True}})
    assert r.status_code == 403 and r.json()["error"]["code"] == "announcement_all_forbidden"
    assert client.post("/api/v1/announcements/preview", headers=t1,
                       json={"users": [u1], "groups": [g.json()["id"]]}).json() == {"recipients": 1}  # author excluded

    q = client.post("/api/v1/announcements", headers=t1, json={
        "kind": "question", "title": "Facture manquante", "subject": "Fournisseur ACME", "body": "Qui a la facture 42 ?",
        "audience": {"groups": [g.json()["id"]], "users": [u1]}})
    assert q.status_code == 201, q.text
    q = q.json()
    assert q["recipient_count"] == 1 and q["response_required"] is True

    # Only the recipient gets the pop-up; an answer is required to dismiss it.
    assert client.get("/api/v1/announcements/inbox", headers=t3).json() == []
    box = client.get("/api/v1/announcements/inbox", headers=t2).json()
    assert [x["id"] for x in box] == [q["id"]] and box[0]["author_name"] == "U"
    r = client.post(f"/api/v1/announcements/{q['id']}/ack", headers=t2, json={})
    assert r.json()["error"]["code"] == "announcement_response_required"
    assert client.post(f"/api/v1/announcements/{q['id']}/ack", headers=t2, json={"response": "Elle est chez Paul"}).status_code == 200
    assert client.get("/api/v1/announcements/inbox", headers=t2).json() == []
    assert client.get("/api/v1/announcements/received", headers=t2).json()[0]["my_response"] == "Elle est chez Paul"

    # The author follows reads and answers; other members cannot.
    det = client.get(f"/api/v1/announcements/{q['id']}", headers=t1).json()
    assert det["answered_count"] == 1 and det["recipients"][0]["response"] == "Elle est chez Paul"
    assert client.get(f"/api/v1/announcements/{q['id']}", headers=t3).status_code == 403
    assert client.get("/api/v1/announcements/sent", headers=t1).json()[0]["seen_count"] == 1

    # Tenant admin: whole organisation, critical incident, sees every announcement and can close one.
    inc = client.post("/api/v1/announcements", headers=admin, json={
        "kind": "incident", "severity": "critical", "title": "Panne OCR", "body": "Le service OCR est indisponible.",
        "audience": {"all": True}}).json()
    assert inc["recipient_count"] == 3
    box = client.get("/api/v1/announcements/inbox", headers=t3).json()
    assert box[0]["severity"] == "critical"
    assert client.post(f"/api/v1/announcements/{inc['id']}/ack", headers=t3, json={}).status_code == 200
    assert {x["id"] for x in client.get("/api/v1/announcements/sent", headers=admin).json()} == {q["id"], inc["id"]}
    assert client.post(f"/api/v1/announcements/{inc['id']}/close", headers=admin).json()["status"] == "closed"
    assert client.get("/api/v1/announcements/inbox", headers=t1).json() == []  # closed: no more pop-up

    # Another organisation never sees nor reaches it.
    other = auth(two_tenants["token_b"])
    assert client.get(f"/api/v1/announcements/{inc['id']}", headers=other).status_code == 404
    r = client.post("/api/v1/announcements", headers=other, json={"title": "Test", "body": "Bonjour", "audience": {"users": [u1]}})
    assert r.json()["error"]["code"] == "announcement_no_recipient"
