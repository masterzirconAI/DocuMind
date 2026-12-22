"""E-mails signed with the organisation's name and logo, with the Doctasens AI QR code to the About page."""

from __future__ import annotations

import io
from email.message import EmailMessage
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from tests.conftest import auth

SMTP = {"enabled": True, "host": "smtp.mailer.example.net", "port": 587, "security": "starttls", "from_name": "Doctasens AI",
        "from_email": "no-reply@doctasens.example.net"}


def _png(w: int = 900, h: int = 300) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (w, h), (20, 120, 200)).save(buf, "PNG")
    return buf.getvalue()


def test_branded_email_with_logo_and_qr(client: TestClient, root_token: str, two_tenants: dict) -> None:
    a, root, tid = auth(two_tenants["token_a"]), auth(root_token), two_tenants["a"]["id"]
    v = client.get("/api/v1/tenant/branding", headers=a).json()
    assert v["display_name"] == v["tenant_name"] and not v["has_logo"] and v["about_url"] == "https://doctasensAI.zirconai.fr/About"
    assert client.put("/api/v1/tenant/branding", headers=a, json={"sender_name": 'Bad "name"'}).json()["error"]["code"] == "invalid_sender_name"
    v = client.put("/api/v1/tenant/branding", headers=a, json={"sender_name": "Acme Industrie", "reply_to": "contact@acme.example.com"}).json()
    assert v["display_name"] == "Acme Industrie"
    assert client.post("/api/v1/tenant/branding/logo", headers=a, files={"file": ("x.txt", b"not an image", "text/plain")}).json()["error"]["code"] == "logo_format"
    v = client.post("/api/v1/tenant/branding/logo", headers=a, files={"file": ("logo.png", _png(), "image/png")}).json()
    assert v["has_logo"] and v["logo_data_url"].startswith("data:image/png;base64,")
    # The logo is re-encoded small; the preview shows logo and QR inline.
    html = client.get("/api/v1/tenant/branding/preview", headers=a).text
    assert html.count("data:image/png;base64,") >= 3 and "Acme Industrie" in html
    # The Pilot sees and edits the same identity; other organisations are untouched.
    assert client.get(f"/api/v1/platform/tenants/{tid}/branding", headers=root).json()["sender_name"] == "Acme Industrie"
    assert client.get("/api/v1/tenant/branding", headers=auth(two_tenants["token_b"])).json()["has_logo"] is False

    client.put("/api/v1/platform/smtp", headers=root, json=SMTP)
    sent: list[EmailMessage] = []
    with patch("app.services.smtp_service.deliver", side_effect=lambda cfg, msg: sent.append(msg)):
        from app.services.notification_service import send_email

        send_email("lea@client.example.org", "Document à valider", "Bonjour,\n\nVoir https://app.example.com/d/1", tenant_id=tid)
        send_email("someone@example.org", "Réinitialisation", "Bonjour")  # platform e-mail: no organisation
    m = sent[0]
    assert m["From"] == "Acme Industrie <no-reply@doctasens.example.net>" and m["Reply-To"] == "contact@acme.example.com"
    plain = m.get_body(("plain",)).get_content()
    html_part = m.get_body(("html",))
    assert "https://doctasensAI.zirconai.fr/About" in plain and "cid:logo-organisation@doctasens" in html_part.get_content()
    images = [p for p in m.walk() if p.get_content_maintype() == "image"]
    assert {p["Content-ID"] for p in images} == {"<qr-doctasens@doctasens>", "<logo-organisation@doctasens>"}
    p = sent[1]
    assert p["From"] == "Doctasens AI <no-reply@doctasens.example.net>"
    assert {i["Content-ID"] for i in p.walk() if i.get_content_maintype() == "image"} == {"<qr-doctasens@doctasens>"}
    qr = next(p for p in images if "qr" in p["Content-ID"]).get_content()
    cv2 = pytest.importorskip("cv2")  # decoding check only where OpenCV is installed
    import numpy as np

    decoded, *_ = cv2.QRCodeDetector().detectAndDecode(cv2.imdecode(np.frombuffer(qr, np.uint8), cv2.IMREAD_COLOR))
    assert decoded == "https://doctasensAI.zirconai.fr/About"
