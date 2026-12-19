"""System document certification: issue → public verification → tamper detection → revocation.

Azure Key Vault is replaced by a local HMAC so the whole flow runs without cloud credentials.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import io

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader

from app.services import certification_service
from tests.conftest import auth
from tests.test_documents import text_pdf

_KEY = b"test-only-key"


@pytest.fixture()
def fake_vault(monkeypatch: pytest.MonkeyPatch) -> None:
    def sign(payload: bytes) -> tuple[str, str, str]:
        return base64.b64encode(hmac.new(_KEY, payload, hashlib.sha256).digest()).decode(), "test-key", "HS256-TEST"

    def verify(payload: bytes, signature: str, key_id: str, algorithm: str) -> bool:
        return hmac.compare_digest(sign(payload)[0], signature)

    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "certification_public_base_url", "https://ged.example.com")
    monkeypatch.setattr(certification_service, "_sign", sign)
    monkeypatch.setattr(certification_service, "_verify", verify)


def test_certify_verify_and_revoke(client: TestClient, two_tenants: dict, fake_vault: None) -> None:
    ta, tb = two_tenants["token_a"], two_tenants["token_b"]
    doc_id = client.post("/api/v1/documents", headers=auth(ta),
                         files={"file": ("attestation.pdf", text_pdf(["Attestation de conformite"]), "application/pdf")}).json()["id"]

    # Another tenant cannot certify it.
    assert client.post(f"/api/v1/documents/{doc_id}/certify", headers=auth(tb)).status_code == 404
    r = client.post(f"/api/v1/documents/{doc_id}/certify", headers=auth(ta))
    assert r.status_code == 200, r.text
    cert = r.json()
    vid = cert["verification_id"]
    assert len(vid) >= 40
    # Idempotent for the same version.
    assert client.post(f"/api/v1/documents/{doc_id}/certify", headers=auth(ta)).json()["verification_id"] == vid

    pdf = client.get(f"/api/v1/documents/{doc_id}/certified", headers=auth(ta))
    assert pdf.status_code == 200 and PdfReader(io.BytesIO(pdf.content)).pages
    assert client.get(f"/api/v1/documents/{doc_id}/certified", headers=auth(tb)).status_code == 404

    listed = client.get(f"/api/v1/documents/{doc_id}/certifications", headers=auth(ta)).json()
    assert listed[0]["verification_id"] == vid and listed[0]["current"] and listed[0]["verification_url"].endswith(vid)
    assert client.get(f"/api/v1/documents/{doc_id}/certifications", headers=auth(tb)).status_code == 404

    ok = client.get(f"/api/v1/verify/{vid}").json()  # public, no token
    assert ok["status"] == "authentic" and ok["authentic"] is True and ok["metadata"]["title"]
    assert client.get("/api/v1/verify/not-a-real-id").json() == {"status": "not_found", "authentic": False}

    # A new version makes the certificate obsolete.
    client.post(f"/api/v1/documents/{doc_id}/versions", headers=auth(ta),
                files={"file": ("attestation.pdf", text_pdf(["Attestation modifiee"]), "application/pdf")})
    assert client.get(f"/api/v1/verify/{vid}").json()["status"] == "obsolete_version"

    r = client.post(f"/api/v1/documents/{doc_id}/certifications/{vid}/revoke", headers=auth(ta), json={"reason": "Erreur d'émission"})
    assert r.status_code == 200, r.text
    assert client.get(f"/api/v1/verify/{vid}").json()["status"] == "revoked"


def test_certification_not_configured_is_explicit(client: TestClient, two_tenants: dict) -> None:
    ta = two_tenants["token_a"]
    doc_id = client.post("/api/v1/documents", headers=auth(ta),
                         files={"file": ("a.pdf", text_pdf(["A"]), "application/pdf")}).json()["id"]
    r = client.post(f"/api/v1/documents/{doc_id}/certify", headers=auth(ta))
    assert r.status_code == 422 and "not configured" in r.json()["error"]["message"]
