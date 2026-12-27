"""DocuSign connector: configuration (key encrypted, test with consent), envelope sending, status sync, signed version."""
from __future__ import annotations

import json

import httpx
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from app.database.session import session_scope
from app.services import esign_docusign, signature_service
from tests.conftest import auth
from tests.test_documents import text_pdf


def _pem() -> str:
    k = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL, serialization.NoEncryption()).decode()


def test_docusign_flow(client: TestClient, two_tenants: dict) -> None:
    admin = auth(two_tenants["token_a"])
    state = {"consent": False, "status": "sent", "envelopes": []}

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("/oauth/token"):
            if not state["consent"]:
                return httpx.Response(400, json={"error": "consent_required"})
            return httpx.Response(200, json={"access_token": "tok", "expires_in": 3600})
        if url.endswith("/oauth/userinfo"):
            return httpx.Response(200, json={"accounts": [{"account_id": "acc-1", "is_default": True, "base_uri": "https://demo.docusign.net", "account_name": "Acme"}]})
        assert request.headers["authorization"] == "Bearer tok"
        if request.method == "POST" and url.endswith("/accounts/acc-1/envelopes"):
            body = json.loads(request.content)
            state["envelopes"].append(body)
            return httpx.Response(201, json={"envelopeId": "env-42", "status": "sent"})
        if url.endswith("/envelopes/env-42/recipients"):
            st = "completed" if state["status"] == "completed" else "sent"
            return httpx.Response(200, json={"signers": [{"email": "client@ext.example.com", "status": st, "signedDateTime": "2026-12-28T10:00:00Z"}]})
        if "/envelopes/env-42/documents/combined" in url:
            return httpx.Response(200, content=text_pdf("Contrat signe DocuSign"), headers={"content-type": "application/pdf"})
        if url.endswith("/envelopes/env-42") and request.method == "GET":
            return httpx.Response(200, json={"status": state["status"]})
        if url.endswith("/envelopes/env-42") and request.method == "PUT":
            state["status"] = "voided"
            return httpx.Response(200, json={})
        return httpx.Response(404, json={"message": "unexpected " + url})

    esign_docusign.transport = httpx.MockTransport(handler)
    esign_docusign._tokens.clear()
    try:
        assert client.get("/api/v1/esign/providers", headers=admin).json() == {"docusign": False}
        bad = client.put("/api/v1/esign/docusign", headers=admin, json={"integration_key": "ik", "user_id": "u", "private_key": "nope"})
        assert bad.status_code == 422
        cfg = client.put("/api/v1/esign/docusign", headers=admin, json={"enabled": True, "integration_key": "ik", "user_id": "u-guid", "private_key": _pem()}).json()
        assert cfg["private_key_set"] and not cfg["enabled"] and "private_key" not in json.dumps(cfg).replace("private_key_set", "")
        t = client.post("/api/v1/esign/docusign/test", headers=admin)
        assert t.status_code == 409 and t.json()["error"]["code"] == "docusign_consent_required" and "oauth/auth" in t.json()["error"]["details"]["consent_url"]
        state["consent"] = True
        t = client.post("/api/v1/esign/docusign/test", headers=admin).json()
        assert t["account_name"] == "Acme" and t["base_uri"] == "https://demo.docusign.net"
        assert client.put("/api/v1/esign/docusign", headers=admin, json={"enabled": True}).json()["enabled"]
        assert client.get("/api/v1/esign/providers", headers=admin).json() == {"docusign": True}

        doc = client.post("/api/v1/documents", headers=admin, files={"file": ("contrat.pdf", text_pdf("Contrat de service"), "application/pdf")}).json()
        r = client.post(f"/api/v1/documents/{doc['id']}/signatures", headers=admin, json={
            "title": "Contrat", "provider": "docusign", "signers": [{"email": "client@ext.example.com", "full_name": "Client Atlas"}]})
        assert r.status_code == 201, r.text
        req = r.json()
        assert req["provider"] == "docusign" and req["links"] == [] and state["envelopes"][0]["recipients"]["signers"][0]["email"] == "client@ext.example.com"
        state["status"] = "completed"
        with session_scope(bypass_rls=True) as db:
            out = signature_service.sweep(db)
        assert out["docusign_updated"] == 1
        after = client.get(f"/api/v1/documents/{doc['id']}/signatures", headers=admin).json()[0]
        assert after["status"] == "completed" and after["signers"][0]["status"] == "signed"
        assert client.get(f"/api/v1/documents/{doc['id']}", headers=admin).json()["current_version"] == 2

        # cancelling a DocuSign request voids the envelope
        state["status"] = "sent"
        doc2 = client.post("/api/v1/documents", headers=admin, files={"file": ("c2.pdf", text_pdf("Avenant"), "application/pdf")}).json()
        r2 = client.post(f"/api/v1/documents/{doc2['id']}/signatures", headers=admin, json={
            "provider": "docusign", "signers": [{"email": "client@ext.example.com", "full_name": "Client Atlas"}]}).json()
        assert client.post(f"/api/v1/signatures/{r2['id']}/cancel", headers=admin, json={"reason": "erreur"}).status_code == 200
        assert state["status"] == "voided"
    finally:
        esign_docusign.transport = None
        esign_docusign._tokens.clear()
