from __future__ import annotations

from fastapi.testclient import TestClient

from tests.conftest import auth


def test_invoices_numbering_pdf_and_access(client: TestClient, root_token: str, two_tenants: dict) -> None:
    admin, other = two_tenants["token_a"], two_tenants["token_b"]
    tid = two_tenants["a"]["id"]
    # a licence request approved by admin then Pilot creates a billing line
    client.put("/api/v1/platform/prices/projects", headers=auth(root_token), json={
        "billing_mode": "per_tenant", "unit_price_cents": 120000, "currency": "EUR", "is_active": True})
    req = client.post("/api/v1/licences/requests", headers=auth(admin), json={"module": "projects", "quantity": 1}).json()
    client.post(f"/api/v1/licences/requests/{req['id']}/admin-decision", headers=auth(admin), json={"approve": True}) if req["status"] == "pending_admin" else None
    client.post(f"/api/v1/platform/licence-requests/{req['id']}/decision", headers=auth(root_token), json={"approve": True})

    listing = client.get("/api/v1/platform/invoices", headers=auth(root_token)).json()
    assert any(t["tenant_id"] == tid and t["amount_cents"] == 120000 for t in listing["to_invoice"])
    # seller details are required before issuing
    r = client.post("/api/v1/platform/invoices", headers=auth(root_token), json={"tenant_id": tid})
    assert r.status_code == 422 and r.json()["error"]["code"] == "seller_missing"
    client.put("/api/v1/platform/billing/seller", headers=auth(root_token), json={
        "name": "DocuMind SAS", "address": "1 rue de la Paix\n75002 Paris", "vat_number": "FR00123456789", "vat_rate": 20,
        "payment_days": 30, "prefix": "DM", "iban": "FR76 0000 0000 0000", "legal_mentions": "Pénalités de retard : 3 fois le taux légal."})
    client.put("/api/v1/licences/billing-profile", headers=auth(admin), json={"name": "Acme Industries", "address": "2 av. X, Lyon", "vat_number": "FR99"})
    inv = client.post("/api/v1/platform/invoices", headers=auth(root_token), json={"tenant_id": tid}).json()
    assert inv["number"].startswith("DM-") and inv["number"].endswith("-0001")
    assert inv["subtotal_cents"] == 120000 and inv["vat_cents"] == 24000 and inv["total_cents"] == 144000
    again = client.post("/api/v1/platform/invoices", headers=auth(root_token), json={"tenant_id": tid})
    assert again.json()["error"]["code"] == "nothing_to_invoice"

    # tenant admin sees and downloads its invoice; the other tenant does not
    mine = client.get("/api/v1/licences/invoices", headers=auth(admin)).json()
    assert [i["number"] for i in mine] == [inv["number"]]
    pdf = client.get(f"/api/v1/licences/invoices/{inv['id']}/pdf", headers=auth(admin))
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF" and pdf.headers["content-type"] == "application/pdf"
    assert client.get("/api/v1/licences/invoices", headers=auth(other)).json() == []
    assert client.get(f"/api/v1/licences/invoices/{inv['id']}/pdf", headers=auth(other)).status_code == 404
    import io

    from pypdf import PdfReader

    text = PdfReader(io.BytesIO(pdf.content)).pages[0].extract_text()
    assert inv["number"] in text and "Acme Industries" in text and "DocuMind SAS" in text and "1 440,00" in text

    # paid, then cancelling is still allowed only on non-cancelled; cancelled lines become billable again
    assert client.post(f"/api/v1/platform/invoices/{inv['id']}/status", headers=auth(root_token), json={"status": "paid"}).json()["status"] == "paid"
    assert client.post(f"/api/v1/platform/invoices/{inv['id']}/status", headers=auth(root_token), json={"status": "cancelled"}).json()["status"] == "cancelled"
    inv2 = client.post("/api/v1/platform/invoices", headers=auth(root_token), json={"tenant_id": tid}).json()
    assert inv2["number"].endswith("-0002")
    assert client.post("/api/v1/platform/invoices", headers=auth(admin), json={"tenant_id": tid}).status_code == 403
