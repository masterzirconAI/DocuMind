"""Pilot SMTP settings: stored encrypted, applied to the next e-mail without restart, testable from the portal."""

from __future__ import annotations

from unittest.mock import patch

from fastapi.testclient import TestClient

from tests.conftest import auth

BODY = {"enabled": True, "host": "smtp.mailer.example.net", "port": 465, "username": "apikey", "password": "smtp-secret-123",
        "security": "ssl", "from_name": "Doctasens AI", "from_email": "no-reply@doctasens.example.net"}


def test_pilot_smtp_settings_apply_to_the_next_email(client: TestClient, root_token: str, two_tenants: dict) -> None:
    root = auth(root_token)
    v = client.get("/api/v1/platform/smtp", headers=root).json()
    assert v["enabled"] is False and v["active_source"] in ("none", "environment")
    r = client.put("/api/v1/platform/smtp", headers=root, json={**BODY, "from_email": None})
    assert r.json()["error"]["code"] == "smtp_incomplete"

    v = client.put("/api/v1/platform/smtp", headers=root, json=BODY).json()
    assert v["active_source"] == "pilot" and v["password_hint"] == "…-123" and "smtp-secret" not in str(v)
    # Saving without a password keeps it.
    client.put("/api/v1/platform/smtp", headers=root, json={**BODY, "password": None, "port": 2465})

    sent = []
    with patch("app.services.smtp_service.deliver", side_effect=lambda cfg, msg: sent.append((cfg, msg))):
        from app.services.notification_service import email_configured, send_email

        assert email_configured()
        send_email("lea@acme.example.com", "Bonjour", "Texte")
        r = client.post("/api/v1/platform/smtp/test", headers=root, json={"to": "pilot@example.org"}).json()
    assert r["ok"] and r["source"] == "pilot"
    cfg, msg = sent[0]
    assert (cfg.host, cfg.port, cfg.security, cfg.password) == ("smtp.mailer.example.net", 2465, "ssl", "smtp-secret-123")
    assert msg["From"] == "Doctasens AI <no-reply@doctasens.example.net>" and msg["To"] == "lea@acme.example.com"
    assert client.get("/api/v1/platform/smtp", headers=root).json()["last_test"]["ok"] is True

    # Disabled again → the environment settings (here none) take over.
    client.put("/api/v1/platform/smtp", headers=root, json={**BODY, "enabled": False})
    assert client.get("/api/v1/platform/smtp", headers=root).json()["active_source"] in ("none", "environment")
    # Tenant admins have no access.
    assert client.get("/api/v1/platform/smtp", headers=auth(two_tenants["token_a"])).status_code in (401, 403)
