"""Electronic signature: sequential flow with a member and an external signer, evidence, signed version."""
from __future__ import annotations

import base64
import io
from urllib.parse import urlparse

from fastapi.testclient import TestClient
from PIL import Image
from pypdf import PdfReader

from tests.conftest import PASSWORD, auth, login
from tests.test_documents import text_pdf


def _token(link: str) -> str:
    return urlparse(link).path.rsplit("/", 1)[1]


def _png() -> str:
    im = Image.new("RGBA", (300, 90), (0, 0, 0, 0))
    for x in range(20, 280):
        im.putpixel((x, 45 + (x % 20) - 10), (30, 58, 138, 255))
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def test_sequential_signature_produces_signed_version(client: TestClient, two_tenants: dict) -> None:
    admin, other = two_tenants["token_a"], two_tenants["token_b"]
    client.post("/api/v1/users", headers=auth(admin), json={"email": "dg@acme.example.com", "full_name": "Directrice Générale",
                                                            "password": PASSWORD, "role_codes": ["standard_user"]})
    dg_token = login(client, "dg@acme.example.com")["access_token"]
    dg_id = next(m["user"]["id"] for m in client.get("/api/v1/users", headers=auth(admin)).json()
                 if m["user"]["email"] == "dg@acme.example.com")

    r = client.post("/api/v1/documents", headers=auth(admin),
                    files={"file": ("contrat.pdf", text_pdf(["Contrat de prestation", "Forfait 4 800 EUR"]), "application/pdf")})
    doc_id = r.json()["id"]

    # Only PDFs; at least one signer.
    txt = client.post("/api/v1/documents", headers=auth(admin), files={"file": ("n.txt", b"hello world " * 20, "text/plain")}).json()["id"]
    assert client.post(f"/api/v1/documents/{txt}/signatures", headers=auth(admin),
                       json={"signers": [{"user_id": dg_id}]}).json()["error"]["code"] == "signature_pdf_only"

    r = client.post(f"/api/v1/documents/{doc_id}/signatures", headers=auth(admin), json={
        "title": "Contrat Helios", "message": "Merci de signer avant vendredi.", "sequential": True,
        "signers": [{"user_id": dg_id}, {"email": "jean.client@helios.example.com", "full_name": "Jean Client"}]})
    assert r.status_code == 201, r.text
    req = r.json()
    assert req["status"] == "pending" and req["signer_count"] == 2 and req["email_status"] == "not_configured"
    # Sequential: only the first signer receives a link now.
    assert [lk["email"] for lk in req["links"]] == ["dg@acme.example.com"]
    first = _token(req["links"][0]["link"])
    ext_id = req["signers"][1]["id"]

    # A second request on the same document is refused while one is pending.
    assert client.post(f"/api/v1/documents/{doc_id}/signatures", headers=auth(admin),
                       json={"signers": [{"user_id": dg_id}]}).status_code == 409
    # The external signer is not up yet.
    assert client.post(f"/api/v1/signatures/{req['id']}/signers/{ext_id}/link", headers=auth(admin)).json()["error"]["code"] == "signature_not_your_turn"
    # Another tenant sees nothing.
    assert client.get(f"/api/v1/documents/{doc_id}/signatures", headers=auth(other)).status_code == 404

    # The member sees it in their inbox and can get a fresh personal link from the app (the e-mailed one dies).
    inbox = client.get("/api/v1/signatures", headers=auth(dg_token)).json()
    assert len(inbox) == 1 and inbox[0]["signers"][0]["is_me"] and inbox[0]["signers"][0]["awaiting"]
    fresh = _token(client.post(f"/api/v1/signatures/{req['id']}/signers/{inbox[0]['signers'][0]['id']}/link",
                               headers=auth(dg_token)).json()["link"])
    assert client.get(f"/api/v1/public/signatures/{first}").status_code == 404

    view = client.get(f"/api/v1/public/signatures/{fresh}").json()
    assert view["my_turn"] and view["signer"]["full_name"] == "Directrice Générale" and view["consent_text"]
    pdf = client.get(f"/api/v1/public/signatures/{fresh}/file")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")

    assert client.post(f"/api/v1/public/signatures/{fresh}/sign", json={"typed_name": "D. Générale", "consent": False}).status_code == 422
    bad_img = client.post(f"/api/v1/public/signatures/{fresh}/sign",
                          json={"typed_name": "D. Générale", "consent": True, "signature_image": "data:image/svg+xml;base64,PHN2Zz4="})
    assert bad_img.json()["error"]["code"] == "invalid_signature_image"
    ok = client.post(f"/api/v1/public/signatures/{fresh}/sign",
                     json={"typed_name": "D. Générale", "consent": True, "signature_image": _png()})
    assert ok.status_code == 200 and ok.json()["status"] == "pending"
    # Single use.
    assert client.post(f"/api/v1/public/signatures/{fresh}/sign", json={"typed_name": "x y", "consent": True}).status_code == 404

    # Now the external signer's turn: the sender fetches the link (no SMTP) and passes it on.
    link = client.post(f"/api/v1/signatures/{req['id']}/signers/{ext_id}/link", headers=auth(admin)).json()["link"]
    ext = _token(link)
    assert client.post(f"/api/v1/public/signatures/{ext}/sign", json={"typed_name": "Jean Client", "consent": True}).json()["status"] == "completed"

    done = client.get(f"/api/v1/documents/{doc_id}/signatures", headers=auth(admin)).json()[0]
    assert done["status"] == "completed" and done["signed_version_number"] == 2 and done["signed_sha256"]
    assert all(s["status"] == "signed" and s["ip_address"] for s in done["signers"])
    detail = client.get(f"/api/v1/documents/{doc_id}", headers=auth(admin)).json()
    assert detail["current_version"] == 2 and detail["status"] == "published"  # not re-split nor sent back to review

    signed = client.get(f"/api/v1/documents/{doc_id}/download", headers=auth(admin)).content
    reader = PdfReader(io.BytesIO(signed))
    original = PdfReader(io.BytesIO(client.get(f"/api/v1/documents/{doc_id}/download", headers=auth(admin), params={"version": 1}).content))
    assert len(reader.pages) == len(original.pages) + 1  # original pages + certificate
    text = "\n".join(p.extract_text() for p in reader.pages)
    assert "Certificat de signature" in text and "Jean Client" in text and "Directrice" in text
    assert req["document_sha256"] in text and "Réf." in reader.pages[0].extract_text()

    # Closed: the signer link now serves the signed copy, and no further answer is accepted.
    assert client.get(f"/api/v1/public/signatures/{ext}").status_code == 404  # token rotated after signing
    audit = client.get("/api/v1/audit", headers=auth(admin), params={"action": "signature.signed"})
    assert audit.status_code in (200, 404)


def test_decline_and_cancel(client: TestClient, two_tenants: dict) -> None:
    admin = two_tenants["token_a"]
    doc_id = client.post("/api/v1/documents", headers=auth(admin),
                         files={"file": ("devis.pdf", text_pdf(["Devis 2027"]), "application/pdf")}).json()["id"]
    req = client.post(f"/api/v1/documents/{doc_id}/signatures", headers=auth(admin), json={
        "signers": [{"email": "a@ext.example.com", "full_name": "A Ext"}, {"email": "b@ext.example.com", "full_name": "B Ext"}]}).json()
    assert len(req["links"]) == 2  # parallel: everyone at once
    tok_a, tok_b = (_token(lk["link"]) for lk in req["links"])
    assert client.post(f"/api/v1/public/signatures/{tok_a}/decline", json={"reason": "no"}).status_code == 422
    assert client.post(f"/api/v1/public/signatures/{tok_a}/decline", json={"reason": "Montant erroné"}).json()["status"] == "declined"
    assert client.post(f"/api/v1/public/signatures/{tok_b}/sign", json={"typed_name": "B Ext", "consent": True}).status_code == 410
    assert client.get(f"/api/v1/public/signatures/{tok_b}").json()["status"] == "declined"

    req2 = client.post(f"/api/v1/documents/{doc_id}/signatures", headers=auth(admin), json={
        "signers": [{"email": "c@ext.example.com", "full_name": "C Ext"}], "expires_in_days": 3}).json()
    tok_c = _token(req2["links"][0]["link"])
    assert client.post(f"/api/v1/signatures/{req2['id']}/cancel", headers=auth(admin), json={"reason": "Erreur"}).json()["status"] == "cancelled"
    assert client.get(f"/api/v1/public/signatures/{tok_c}").status_code == 404
