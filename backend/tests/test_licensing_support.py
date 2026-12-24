"""Licence requests (member → admin → Pilot → licence + billing), support tickets, OCR rights, rules extraction."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.conftest import PASSWORD, auth, login
from tests.test_documents import scanned_png


def member(client: TestClient, admin: str, email: str) -> str:
    client.post("/api/v1/users", headers=auth(admin), json={"email": email, "full_name": email.split("@")[0].title(),
                                                            "password": PASSWORD, "role_codes": ["standard_user"]})
    return login(client, email)["access_token"]


def test_licence_request_flow_and_billing(client: TestClient, root_token: str, two_tenants: dict) -> None:
    root, admin, tid = auth(root_token), two_tenants["token_a"], two_tenants["a"]["id"]
    user = member(client, admin, "julie@acme.example.com")
    colleague = member(client, admin, "paul@acme.example.com")
    assert client.put("/api/v1/platform/prices/projects", headers=root, json={
        "billing_mode": "per_user", "unit_price_cents": 12_000}).status_code == 200
    client.put("/api/v1/platform/prices/sso", headers=root, json={"billing_mode": "per_tenant", "unit_price_cents": 90_000})
    assert client.put("/api/v1/platform/prices/projects", headers=auth(admin), json={
        "billing_mode": "per_user", "unit_price_cents": 1}).status_code == 403
    cat = {c["module"]: c for c in client.get("/api/v1/licences/catalogue", headers=auth(user)).json()}
    assert cat["projects"]["unit_price_cents"] == 12_000 and cat["projects"]["enabled"] is False

    r = client.post("/api/v1/licences/requests", headers=auth(user), json={"module": "projects", "quantity": 5,
                                                                          "comment": "Pour l'équipe compta"})
    assert r.status_code == 201, r.text
    req = r.json()
    assert req["annual_amount_cents"] == 60_000 and req["status"] == "pending_admin"
    per_tenant = client.post("/api/v1/licences/requests", headers=auth(user), json={"module": "sso", "quantity": 40}).json()
    assert per_tenant["quantity"] == 1 and per_tenant["annual_amount_cents"] == 90_000
    assert client.post("/api/v1/licences/requests", headers=auth(user), json={"module": "lina"}).status_code == 422
    # visible to every member of the tenant, not to another tenant
    assert len(client.get("/api/v1/licences/requests", headers=auth(colleague)).json()) == 2
    assert client.get("/api/v1/licences/requests", headers=auth(two_tenants["token_b"])).json() == []
    # the Pilot cannot approve before the tenant administrator
    assert client.post(f"/api/v1/platform/licence-requests/{req['id']}/decision", headers=root,
                       json={"approve": True}).status_code == 409
    assert client.post(f"/api/v1/licences/requests/{req['id']}/admin-decision", headers=auth(user),
                       json={"approve": True}).status_code == 403
    ok = client.post(f"/api/v1/licences/requests/{req['id']}/admin-decision", headers=auth(admin), json={"approve": True})
    assert ok.json()["status"] == "pending_pilot"
    pending = client.get("/api/v1/platform/licence-requests", headers=root, params={"status": "pending_pilot"}).json()
    assert [p["id"] for p in pending] == [req["id"]] and pending[0]["tenant"] == "Acme"
    done = client.post(f"/api/v1/platform/licence-requests/{req['id']}/decision", headers=root,
                       json={"approve": True, "comment": "Bienvenue"}).json()
    assert done["status"] == "approved"
    assert client.get("/api/v1/tenant/features", headers=auth(user)).json()["modules"]["projects"] is True
    bill = client.get("/api/v1/licences/billing", headers=auth(admin)).json()
    assert bill["annual_total_cents"] == 60_000 and bill["entries"][0]["quantity"] == 5
    assert client.get("/api/v1/licences/billing", headers=auth(user)).status_code == 403
    assert client.get("/api/v1/platform/billing", headers=root, params={"tenant_id": tid}).json()["annual_total_cents"] == 60_000
    notes = client.get("/api/v1/notifications", headers=auth(user)).json()["items"]
    assert any("accordée" in n["title"] for n in notes)


def test_support_tickets(client: TestClient, root_token: str, two_tenants: dict) -> None:
    root, admin, tid = auth(root_token), two_tenants["token_a"], two_tenants["a"]["id"]
    user = member(client, admin, "lea@acme.example.com")
    r = client.post("/api/v1/support/tickets", headers=auth(user), json={
        "module": "documents", "title": "L'aperçu ne s'affiche pas", "description": "Écran blanc sur un PDF",
        "context": ["Page : /documents/123", "Erreur API 500 sur GET /documents/123/download"], "priority": "high"})
    assert r.status_code == 201, r.text
    t = r.json()
    assert t["number"] == 1 and t["context"][1].startswith("Erreur API")
    other = member(client, admin, "max@acme.example.com")
    assert client.get("/api/v1/support/tickets", headers=auth(other)).json() == []  # members see their own tickets
    assert len(client.get("/api/v1/support/tickets", headers=auth(admin)).json()) == 1  # admins see all

    queue = client.get("/api/v1/platform/support/tickets", headers=root).json()
    assert queue["counts"]["open"] == 1 and queue["items"][0]["tenant"] == "Acme"
    client.post(f"/api/v1/platform/support/tickets/{t['id']}/messages", headers=root, json={"body": "Pouvez-vous réessayer ?"})
    detail = client.get(f"/api/v1/support/tickets/{t['id']}", headers=auth(user)).json()
    assert detail["status"] == "in_progress" and detail["messages"][0]["from_support"] is True
    docs = client.get(f"/api/v1/platform/support/tenants/{tid}/documents", headers=root)
    assert docs.status_code == 200
    client.put(f"/api/v1/platform/support/tickets/{t['id']}", headers=root, json={"status": "resolved"})
    assert client.get("/api/v1/platform/support/tickets", headers=root, params={"state": "closed"}).json()["counts"]["closed"] == 1
    assert client.get("/api/v1/platform/support/tickets", headers=auth(admin)).status_code == 403
    # the Pilot disables support for the tenant: no new tickets, no support access to its documents
    client.put(f"/api/v1/platform/tenants/{tid}/modules", headers=root, json={"modules": {"support": False}})
    assert client.post("/api/v1/support/tickets", headers=auth(user), json={
        "module": "documents", "title": "Encore", "description": "..."}).status_code == 403
    assert client.get(f"/api/v1/platform/support/tenants/{tid}/documents", headers=root).status_code == 403


def test_ocr_rights_per_tenant_and_document_type(client: TestClient, root_token: str, two_tenants: dict) -> None:
    root, admin, tid = auth(root_token), two_tenants["token_a"], two_tenants["a"]["id"]
    png = scanned_png("FACTURE 2026")
    on = client.post("/api/v1/documents", headers=auth(admin), files={"file": ("scan.png", png, "image/png")}).json()
    assert client.get(f"/api/v1/documents/{on['id']}", headers=auth(admin)).json()["ocr_status"] == "completed"
    # a document type where the administrator turned OCR off
    dtype = client.post("/api/v1/document-types", headers=auth(admin), json={
        "code": "photo", "name": "Photo", "ocr_enabled": False, "fields": []}).json()
    assert dtype["ocr_enabled"] is False
    # default Pilot setting: every incoming document is OCR'd, whatever the type or module says
    forced = client.post("/api/v1/documents", headers=auth(admin), data={"document_type_id": dtype["id"]},
                         files={"file": ("f.png", png, "image/png")}).json()
    assert client.get(f"/api/v1/documents/{forced['id']}", headers=auth(admin)).json()["ocr_status"] == "completed"
    # the Pilot switches automatic OCR off for this tenant: per-type and per-module rights apply again
    r = client.put(f"/api/v1/platform/ocr/tenants/{tid}", headers=root, json={"provider": "tesseract", "auto_all": False})
    assert r.status_code == 200, r.text
    off = client.post("/api/v1/documents", headers=auth(admin), data={"document_type_id": dtype["id"]},
                      files={"file": ("p.png", png, "image/png")}).json()
    assert client.get(f"/api/v1/documents/{off['id']}", headers=auth(admin)).json()["ocr_status"] == "not_configured"
    # the Pilot removes OCR for the whole tenant
    client.put(f"/api/v1/platform/tenants/{tid}/modules", headers=root, json={"modules": {"ocr": False}})
    blocked = client.post("/api/v1/documents", headers=auth(admin), files={"file": ("s2.png", png, "image/png")}).json()
    assert client.get(f"/api/v1/documents/{blocked['id']}", headers=auth(admin)).json()["ocr_status"] == "not_configured"


def test_rules_extraction_without_ai(client: TestClient, two_tenants: dict) -> None:
    admin = two_tenants["token_a"]
    types = {t["code"]: t for t in client.get("/api/v1/document-types", headers=auth(admin)).json()}
    invoice = types["invoice"]
    labels = {f["technical_name"]: f["display_name"] for f in invoice["fields"]}
    text = (f"{labels['invoice_number']} : FA-2026-0099\n{labels['invoice_date']} : 03/12/2026\n"
            f"{labels['total_amount']} : 1 250,50 EUR\n").encode()
    doc = client.post("/api/v1/documents", headers=auth(admin), data={"document_type_id": invoice["id"]},
                      files={"file": ("facture.txt", text, "text/plain")}).json()
    detail = client.get(f"/api/v1/documents/{doc['id']}", headers=auth(admin)).json()
    values = {m["technical_name"]: m for m in detail["metadata"]}
    assert values["invoice_number"]["value"] == "FA-2026-0099" and values["invoice_number"]["source"] == "rules"
    assert values["invoice_date"]["value"] == "2026-12-03"
    assert float(values["total_amount"]["value"]) == 1250.5
    assert values["total_amount"]["validation_status"] == "pending"  # always validated by a human
    assert detail["ai_status"] == "not_configured"
