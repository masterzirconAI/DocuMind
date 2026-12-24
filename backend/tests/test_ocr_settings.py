"""OCR engine chosen by the Pilot: default Tesseract, per-tenant cloud provider, mandatory test, fallback, usage."""

from __future__ import annotations

import tempfile
import uuid
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from app.database.session import session_scope
from app.ocr.engine import extract_text
from app.services import ocr_config_service as svc
from tests.conftest import auth

OK_TEXT = "DOCTASENS FACTURE\nTest OCR 2026"


def _ocr_space_answer(text: str = OK_TEXT, error: bool = False):  # noqa: ANN202
    def fake_post(url, **kwargs):  # noqa: ANN001, ANN202
        assert kwargs["headers"]["apikey"] == "free-key-123"
        body = {"IsErroredOnProcessing": True, "ErrorMessage": ["Invalid API key"]} if error else \
            {"IsErroredOnProcessing": False, "ParsedResults": [{"ParsedText": text}]}
        return httpx.Response(200, json=body, request=httpx.Request("POST", url))
    return fake_post


def test_pilot_ocr_settings(client: TestClient, root_token: str, two_tenants: dict) -> None:
    root = auth(root_token)
    a = two_tenants["a"]
    tid = (a.get("tenant") or a)["id"]

    ov = client.get("/api/v1/platform/ocr", headers=root).json()
    assert ov["default"]["provider"] == "tesseract" and ov["default"]["auto_all"] is True
    assert {"tesseract", "ocr_space", "azure_di", "google_vision", "custom_http"} <= set(ov["providers"])
    assert client.get("/api/v1/platform/ocr", headers=auth(two_tenants["token_a"])).status_code == 403

    # A cloud provider needs its key, and is only saved after a successful live test.
    r = client.put(f"/api/v1/platform/ocr/tenants/{tid}", headers=root, json={"provider": "ocr_space"})
    assert r.json()["error"]["code"] == "ocr_secret_required"
    with patch("app.ocr.providers.httpx.post", side_effect=_ocr_space_answer(error=True)):
        r = client.put(f"/api/v1/platform/ocr/tenants/{tid}", headers=root, json={"provider": "ocr_space", "secret": "free-key-123"})
    assert r.json()["error"]["code"] == "ocr_test_failed" and "Invalid API key" in r.json()["error"]["message"]
    with patch("app.ocr.providers.httpx.post", side_effect=_ocr_space_answer()):
        r = client.put(f"/api/v1/platform/ocr/tenants/{tid}", headers=root, json={"provider": "ocr_space", "secret": "free-key-123"})
    assert r.status_code == 200, r.text
    saved = r.json()
    assert saved["has_secret"] and "secret_encrypted" not in saved and "free-key-123" not in r.text and saved["last_test"]["status"] == "ok"

    t = client.get(f"/api/v1/platform/ocr/tenants/{tid}", headers=root).json()
    assert t["override"]["provider"] == "ocr_space" and t["default"]["provider"] == "tesseract"

    # The tenant's pipeline uses OCR.space; a provider outage falls back to Tesseract (logged, marked on the page).
    with session_scope(bypass_rls=True) as db, tempfile.TemporaryDirectory() as tmp:
        img_path = svc._sample_image(Path(tmp))
        provider, cfg = svc.provider_for(db, uuid.UUID(tid))
        assert cfg["source"] == "tenant" and provider is not None and provider.name == "ocr_space"
        with patch("app.ocr.providers.httpx.post", side_effect=_ocr_space_answer("Bonjour du cloud")):
            res = extract_text(img_path, "image/png", provider=provider)
        assert res.pages[0].method == "ocr_space" and "cloud" in res.full_text
        with patch("app.ocr.providers.httpx.post", side_effect=httpx.ConnectError("down")), patch("app.ocr.providers.time.sleep"):
            res = extract_text(img_path, "image/png", provider=provider)
        assert res.pages[0].method == "tesseract_fallback" and "DOCTASENS" in res.full_text.upper()
        svc.record_usage(db, uuid.UUID(tid), "ocr_space", 3)
    assert client.get(f"/api/v1/platform/ocr/tenants/{tid}", headers=root).json()["usage"]["ocr_space"] == 3

    # Other tenants keep the platform default; the override can be removed.
    other = [x for x in client.get("/api/v1/platform/ocr", headers=root).json()["tenants"] if x["id"] != tid][0]
    assert other["effective_provider"] == "tesseract" and other["override"] is None
    assert client.delete(f"/api/v1/platform/ocr/tenants/{tid}", headers=root).json() == {"ok": True}
    with session_scope(bypass_rls=True) as db:
        assert svc.effective(db, uuid.UUID(tid))["provider"] == "tesseract"

    # Tesseract as default: tested live (binary bundled in the image).
    r = client.put("/api/v1/platform/ocr/default", headers=root, json={"provider": "tesseract", "languages": "fra+eng", "auto_all": True})
    assert r.status_code == 200 and r.json()["last_test"]["status"] == "ok"
