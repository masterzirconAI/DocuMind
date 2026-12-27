"""Filters and reports by prompt, external sharing switch, external assignment (comment + workflow step),
coloured sticky notes, discussions on a document or a binder."""
from __future__ import annotations

import json

import httpx
from fastapi.testclient import TestClient

from app.ai import providers
from tests.conftest import auth
from tests.test_designer_rules import machine, roles, user


def _doc(client: TestClient, token: str, name: str = "contrat.txt", text: bytes = b"Contrat de maintenance Helios") -> dict:
    r = client.post("/api/v1/documents", headers=auth(token), files={"file": (name, text, "text/plain")})
    assert r.status_code == 201, r.text
    return r.json()


def _llm(out: dict):  # noqa: ANN202
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"model": "m", "choices": [{"message": {"content": json.dumps(out)}}],
                                         "usage": {"prompt_tokens": 3, "completion_tokens": 3}})
    return httpx.MockTransport(handler)


def test_filters_and_reports_by_prompt(client: TestClient, two_tenants: dict) -> None:
    admin = two_tenants["token_a"]
    _doc(client, admin)
    _, std = user(client, admin, "std@acme.example.com")
    assert client.post("/api/v1/document-views/assist", headers=auth(std), json={"request": "mes contrats"}).status_code == 409  # no AI yet
    client.post("/api/v1/ai/providers", headers=auth(admin), json={"name": "L", "kind": "openai_compatible", "base_url": "http://llm.local/v1", "default_model": "m"})
    providers.transport = _llm({"name": "Contrats Helios", "filters": {"q": "Helios", "status": None, "attention": False}, "explanation": "Documents qui parlent d'Helios"})
    try:
        r = client.post("/api/v1/document-views/assist", headers=auth(std), json={"request": "les documents qui parlent d'Helios"})
    finally:
        providers.transport = None
    assert r.status_code == 200, r.text
    prop = r.json()
    assert prop["name"] == "Contrats Helios" and prop["filters"]["q"] == "Helios" and prop["total"] >= 0
    v = client.post("/api/v1/document-views", headers=auth(std), json={"name": prop["name"], "filters": prop["filters"]})
    assert v.status_code == 201 and v.json()["scope"] == "personal"

    providers.transport = _llm({"name": "Documents par statut", "group_by": "status", "metric": "count", "chart": "pie", "filters": {}})
    try:
        r = client.post("/api/v1/reports/assist", headers=auth(admin), json={"request": "répartition des documents par statut en camembert"})
        bad_t = _llm({"name": "x", "group_by": "planet", "filters": {}})
        providers.transport = bad_t
        bad = client.post("/api/v1/reports/assist", headers=auth(admin), json={"request": "n'importe quoi"})
    finally:
        providers.transport = None
    assert r.status_code == 200, r.text
    assert r.json()["definition"]["group_by"] == "status" and r.json()["definition"]["chart"] == "pie" and "rows" in r.json()["result"]
    assert bad.status_code == 422
    saved = client.post("/api/v1/reports", headers=auth(admin), json={"name": r.json()["name"], "definition": r.json()["definition"]})
    assert saved.status_code == 201, saved.text


def test_external_sharing_switch_and_external_assignment(client: TestClient, two_tenants: dict) -> None:
    admin = two_tenants["token_a"]
    s = client.get("/api/v1/shares/settings", headers=auth(admin)).json()
    assert s["module_enabled"] and not s["external_enabled"]
    doc = _doc(client, admin)
    body = {"recipient_email": "client@ext.example.com", "document_ids": [doc["id"]]}
    assert client.post("/api/v1/shares", headers=auth(admin), json=body).json()["error"]["code"] == "sharing_disabled"
    ext_body = {"purpose": "review", "target_ref": doc["id"], "assignee_kind": "external", "external_email": "audit@ext.example.com",
                "external_name": "Cabinet Audit"}
    assert client.post("/api/v1/assignments", headers=auth(admin), json=ext_body).json()["error"]["code"] == "sharing_disabled"
    _, std = user(client, admin, "std2@acme.example.com")
    assert client.put("/api/v1/shares/settings", headers=auth(std), json={"external_enabled": True}).status_code == 403
    assert client.put("/api/v1/shares/settings", headers=auth(admin), json={"external_enabled": True}).json()["external_enabled"]
    share = client.post("/api/v1/shares", headers=auth(admin), json=body).json()
    token = share["link"].rsplit("/", 1)[-1]
    assert client.get(f"/api/v1/public/shares/{token}").status_code == 200

    # external review: open, read, comment, answer
    a = client.post("/api/v1/assignments", headers=auth(admin), json=ext_body)
    assert a.status_code == 201, a.text
    a = a.json()
    assert a["assignee_kind"] == "external" and a["external"]["name"] == "Cabinet Audit" and a["external_link"]
    t = a["external_link"].rsplit("/", 1)[-1]
    v = client.get(f"/api/v1/public/assignments/{t}").json()
    assert v["recipient_name"] == "Cabinet Audit" and v["documents"][0]["id"] == doc["id"] and v["decisions"] == ["commented"]
    f = client.get(f"/api/v1/public/assignments/{t}/documents/{doc['id']}/file")
    assert f.status_code == 200 and b"Helios" in f.content
    assert client.post(f"/api/v1/public/assignments/{t}/comments", json={"text": "Clause 4 à préciser"}).status_code == 200
    assert client.post(f"/api/v1/public/assignments/{t}/decision", json={"decision": "approved"}).status_code == 422
    assert client.post(f"/api/v1/public/assignments/{t}/decision", json={"decision": "commented", "comment": "RAS sinon"}).json()["status"] == "done"
    mine = next(x for x in client.get("/api/v1/assignments?box=sent", headers=auth(admin)).json() if x["id"] == a["id"])
    assert mine["external"]["comments"][0]["text"] == "Clause 4 à préciser" and mine["decision"] == "commented" and mine["external"]["opened"]
    assert client.get("/api/v1/public/assignments/forged-token").status_code == 404

    # external validation of a workflow step
    rid = roles(client, admin)["tenant_admin"]
    wf = machine(client, admin, rid)
    d2 = _doc(client, admin, "devis.txt", b"Devis")
    client.put(f"/api/v1/documents/{d2['id']}/metadata", headers=auth(admin), json={"values": {}, "validate_fields": []})
    inst = client.post(f"/api/v1/documents/{d2['id']}/workflows", headers=auth(admin), json={"definition_id": wf["id"]}).json()
    inst = client.post(f"/api/v1/workflows/instances/{inst['id']}/transitions/submit", headers=auth(admin), json={}).json()
    wf_body = {"purpose": "validation", "target_ref": d2["id"], "assignee_kind": "external", "external_email": "client@ext.example.com",
               "external_name": "Client Atlas", "approve_transition": "approve", "reject_transition": "refuse"}
    assert client.post("/api/v1/assignments", headers=auth(admin), json={**wf_body, "approve_transition": "submit"}).status_code == 422
    a2 = client.post("/api/v1/assignments", headers=auth(admin), json=wf_body)
    assert a2.status_code == 201, a2.text
    t2 = a2.json()["external_link"].rsplit("/", 1)[-1]
    v2 = client.get(f"/api/v1/public/assignments/{t2}").json()
    assert v2["workflow_step"]["state"] == "En revue" and v2["workflow_step"]["reject"] == "Refuser"
    assert client.post(f"/api/v1/public/assignments/{t2}/decision", json={"decision": "rejected"}).status_code == 422  # reason
    r = client.post(f"/api/v1/public/assignments/{t2}/decision", json={"decision": "rejected", "comment": "Prix trop élevé"}).json()
    assert r["transition"] == "refuse"
    hist = next(i for i in client.get(f"/api/v1/documents/{d2['id']}/workflows", headers=auth(admin)).json() if i["id"] == inst["id"])
    assert hist["current_state"] == "refused" and "Client Atlas, externe" in hist["history"][-1]["comment"]

    # the administrator pauses external sharing: links stop
    client.put("/api/v1/shares/settings", headers=auth(admin), json={"external_enabled": False})
    assert client.get(f"/api/v1/public/shares/{token}").status_code in (403, 410)
    assert client.get(f"/api/v1/public/assignments/{t}").status_code == 403


def test_sticky_notes_and_discussions(client: TestClient, two_tenants: dict) -> None:
    admin = two_tenants["token_a"]
    doc = _doc(client, admin)
    sha = client.get(f"/api/v1/documents/{doc['id']}", headers=auth(admin)).json().get("checksum_sha256")
    n = client.post(f"/api/v1/documents/{doc['id']}/comments", headers=auth(admin),
                    json={"body": "Vérifier le montant", "color": "red", "page": 1, "pos_x": 0.4, "pos_y": 0.2})
    assert n.status_code == 201 and n.json()["color"] == "red" and n.json()["kind"] == "note"
    m = client.patch(f"/api/v1/documents/{doc['id']}/comments/{n.json()['id']}", headers=auth(admin), json={"pos_x": 0.6, "color": "yellow"}).json()
    assert m["pos_x"] == 0.6 and m["color"] == "yellow"
    assert client.get(f"/api/v1/documents/{doc['id']}", headers=auth(admin)).json().get("checksum_sha256") == sha
    ro_id, ro = user(client, admin, "lecteur@acme.example.com", "read_only")
    assert client.post(f"/api/v1/documents/{doc['id']}/comments", headers=auth(ro), json={"body": "x", "color": "white"}).status_code == 403

    bob_id, bob = user(client, admin, "bob@acme.example.com")
    eve_id, eve = user(client, admin, "eve@acme.example.com")
    d = client.post("/api/v1/discussions", headers=auth(admin), json={"target_ref": doc["id"], "title": "Renouvellement Helios",
                                                                       "participants": [bob_id], "message": "On renouvelle ?"})
    assert d.status_code == 201, d.text
    did = d.json()["id"]
    assert [m["kind"] for m in d.json()["messages"]] == ["event", "message"]
    assert client.get(f"/api/v1/discussions/{did}", headers=auth(eve)).status_code == 403
    assert client.post(f"/api/v1/discussions/{did}/messages", headers=auth(bob), json={"body": "Oui, avec la révision tarifaire"}).status_code == 201
    assert client.post(f"/api/v1/discussions/{did}/participants", headers=auth(bob), json={"participants": [eve_id]}).status_code == 403
    assert client.post(f"/api/v1/discussions/{did}/participants", headers=auth(admin), json={"participants": [eve_id]}).status_code == 200
    assert client.post(f"/api/v1/discussions/{did}/close", headers=auth(bob), json={}).status_code == 403
    c = client.post(f"/api/v1/discussions/{did}/close", headers=auth(admin), json={"conclusion": "Renouvellement validé"}).json()
    assert c["status"] == "closed" and c["conclusion"] == "Renouvellement validé"
    assert client.post(f"/api/v1/discussions/{did}/messages", headers=auth(eve), json={"body": "trop tard"}).status_code == 422
    full = client.get(f"/api/v1/discussions/{did}", headers=auth(eve)).json()
    assert len([m for m in full["messages"] if m["kind"] == "message"]) == 2 and full["messages"][-1]["kind"] == "event"
    assert any(x["id"] == did for x in client.get(f"/api/v1/discussions?document_id={doc['id']}", headers=auth(bob)).json())
    # someone without access to the document cannot be tagged
    client.post("/api/v1/discussions", headers=auth(two_tenants["token_b"]), json={"target_ref": doc["id"], "title": "x", "participants": [bob_id]})
    assert client.post("/api/v1/discussions", headers=auth(two_tenants["token_b"]),
                       json={"target_ref": doc["id"], "title": "x", "participants": [bob_id]}).status_code in (404, 422)
