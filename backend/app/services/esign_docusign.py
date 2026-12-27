"""DocuSign connector: send a signature request through the organisation's own DocuSign account.

Configuration (administrator, per organisation): integration key, impersonated user id (GUID), account id, environment
(demo / production) and the RSA private key of the integration — the key is encrypted and never shown again. Authentication
uses the JWT grant; the user must have granted consent once (the test gives the consent link when needed).

A request sent with ``provider = "docusign"`` becomes a DocuSign envelope (the PDF version presented for signature,
signers in order or in parallel, a signature field on the last page for each signer). The periodic signature sweep reads
the envelope status: signers' answers are copied, and once the envelope is completed the signed PDF returned by DocuSign
(with its certificate of completion) is added as a new version of the document. Cancelling the request voids the envelope.
"""
from __future__ import annotations

import base64
import time
import uuid
from datetime import UTC, datetime
from typing import Any

import httpx
import jwt
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import Conflict, ValidationFailed
from app.models import TenantSetting

KEY = "esign.docusign"
HOSTS = {"demo": "account-d.docusign.com", "production": "account.docusign.com"}
transport: httpx.BaseTransport | None = None  # tests inject a mock transport
_tokens: dict[str, tuple[str, float]] = {}


class DocuSignError(Conflict):
    pass


def _client() -> httpx.Client:
    return httpx.Client(timeout=30.0, transport=transport)


def raw_config(db: Session, tenant_id: uuid.UUID) -> dict[str, Any]:
    v = db.scalar(select(TenantSetting.value).where(TenantSetting.tenant_id == tenant_id, TenantSetting.key == KEY))
    return dict(v) if isinstance(v, dict) else {}


def public_config(db: Session, tenant_id: uuid.UUID) -> dict[str, Any]:
    c = raw_config(db, tenant_id)
    return {"enabled": bool(c.get("enabled")), "environment": c.get("environment") or "demo", "integration_key": c.get("integration_key") or "",
            "user_id": c.get("user_id") or "", "account_id": c.get("account_id") or "", "base_uri": c.get("base_uri"),
            "private_key_set": bool(c.get("private_key")), "tested_at": c.get("tested_at"), "account_name": c.get("account_name")}


def save(db: Session, tenant_id: uuid.UUID, body: dict[str, Any]) -> dict[str, Any]:
    from app.security.secrets import encrypt

    c = raw_config(db, tenant_id)
    env = body.get("environment") if body.get("environment") in HOSTS else c.get("environment") or "demo"
    for k in ("integration_key", "user_id", "account_id"):
        if body.get(k) is not None:
            c[k] = str(body[k]).strip()[:100]
    if body.get("private_key"):
        pem = str(body["private_key"]).strip()
        if "PRIVATE KEY" not in pem:
            raise ValidationFailed("Collez la clé privée RSA au format PEM (-----BEGIN RSA PRIVATE KEY-----)", code="invalid_key")
        c["private_key"] = encrypt(pem)
    if env != c.get("environment"):
        c.pop("base_uri", None)
        c.pop("tested_at", None)
    c["environment"] = env
    c["enabled"] = bool(body.get("enabled", c.get("enabled", False)))
    if c["enabled"] and not c.get("tested_at"):
        c["enabled"] = False  # turned on only after a successful test
    _store(db, tenant_id, c)
    _tokens.pop(str(tenant_id), None)
    return public_config(db, tenant_id)


def _store(db: Session, tenant_id: uuid.UUID, c: dict[str, Any]) -> None:
    row = db.scalar(select(TenantSetting).where(TenantSetting.tenant_id == tenant_id, TenantSetting.key == KEY))
    if row is None:
        db.add(TenantSetting(tenant_id=tenant_id, key=KEY, value=c))
    else:
        row.value = c
    db.flush()


def consent_url(c: dict[str, Any]) -> str:
    redirect = f"{get_settings().public_app_url.rstrip('/')}/admin/integrations"
    return (f"https://{HOSTS[c.get('environment') or 'demo']}/oauth/auth?response_type=code&scope=signature%20impersonation"
            f"&client_id={c.get('integration_key', '')}&redirect_uri={redirect}")


def _token(tenant_id: uuid.UUID, c: dict[str, Any]) -> str:
    from app.security.secrets import decrypt

    cached = _tokens.get(str(tenant_id))
    if cached and cached[1] > time.time() + 60:
        return cached[0]
    if not (c.get("integration_key") and c.get("user_id") and c.get("private_key")):
        raise ValidationFailed("DocuSign n'est pas configuré (clé d'intégration, utilisateur et clé privée)", code="docusign_not_configured")
    host = HOSTS[c.get("environment") or "demo"]
    now = int(time.time())
    assertion = jwt.encode({"iss": c["integration_key"], "sub": c["user_id"], "aud": host, "iat": now, "exp": now + 3600,
                            "scope": "signature impersonation"}, decrypt(c["private_key"]), algorithm="RS256")
    with _client() as cli:
        r = cli.post(f"https://{host}/oauth/token", data={"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer", "assertion": assertion})
    if r.status_code != 200:
        err = (r.json() if r.headers.get("content-type", "").startswith("application/json") else {}).get("error", r.text[:200])
        if err == "consent_required":
            raise DocuSignError("Autorisation DocuSign requise : ouvrez le lien de consentement une fois, puis relancez le test",
                                code="docusign_consent_required", details={"consent_url": consent_url(c)})
        raise DocuSignError(f"DocuSign a refusé l'authentification : {err}", code="docusign_auth_failed")
    data = r.json()
    _tokens[str(tenant_id)] = (data["access_token"], time.time() + int(data.get("expires_in", 3600)))
    return data["access_token"]


def test(db: Session, tenant_id: uuid.UUID) -> dict[str, Any]:
    c = raw_config(db, tenant_id)
    _tokens.pop(str(tenant_id), None)
    token = _token(tenant_id, c)
    with _client() as cli:
        r = cli.get(f"https://{HOSTS[c.get('environment') or 'demo']}/oauth/userinfo", headers={"Authorization": f"Bearer {token}"})
    if r.status_code != 200:
        raise DocuSignError("Impossible de lire le compte DocuSign", code="docusign_userinfo_failed")
    accounts = r.json().get("accounts") or []
    acc = next((a for a in accounts if a.get("account_id") == c.get("account_id")), None) or next((a for a in accounts if a.get("is_default")), None)
    if acc is None:
        raise DocuSignError("Aucun compte DocuSign accessible pour cet utilisateur", code="docusign_no_account")
    c.update({"account_id": acc["account_id"], "base_uri": acc["base_uri"].rstrip("/"), "account_name": acc.get("account_name"),
              "tested_at": datetime.now(UTC).isoformat(timespec="seconds")})
    _store(db, tenant_id, c)
    return public_config(db, tenant_id)


def enabled(db: Session, tenant_id: uuid.UUID) -> bool:
    c = raw_config(db, tenant_id)
    return bool(c.get("enabled") and c.get("base_uri"))


def _api(tenant_id: uuid.UUID, c: dict[str, Any], method: str, path: str, **kw: Any) -> httpx.Response:
    token = _token(tenant_id, c)
    url = f"{c['base_uri']}/restapi/v2.1/accounts/{c['account_id']}{path}"
    with _client() as cli:
        r = cli.request(method, url, headers={"Authorization": f"Bearer {token}"}, **kw)
    if r.status_code >= 400:
        msg = r.text[:300]
        try:
            msg = r.json().get("message") or msg
        except ValueError:
            pass
        raise DocuSignError(f"DocuSign : {msg}", code="docusign_api_error")
    return r


def send_envelope(db: Session, req: Any, signers: list[Any], pdf: bytes, *, file_name: str, page_count: int | None) -> str:
    c = raw_config(db, req.tenant_id)
    if not enabled(db, req.tenant_id):
        raise ValidationFailed("DocuSign n'est pas activé pour votre organisation", code="docusign_disabled")
    last = max(1, int(page_count or 1))
    recipients = []
    for i, s in enumerate(signers, start=1):
        recipients.append({"email": s.email, "name": s.full_name, "recipientId": str(i), "routingOrder": str(s.position if req.sequential else 1),
                           "clientUserId": None,
                           "tabs": {"signHereTabs": [{"documentId": "1", "pageNumber": str(last), "xPosition": str(60 + ((i - 1) % 3) * 170),
                                                      "yPosition": str(680 - ((i - 1) // 3) * 60)}]}})
        recipients[-1].pop("clientUserId")
    body = {"emailSubject": req.title[:100], "emailBlurb": (req.message or "")[:2000], "status": "sent",
            "documents": [{"documentBase64": base64.b64encode(pdf).decode(), "name": file_name[:100], "fileExtension": "pdf", "documentId": "1"}],
            "recipients": {"signers": recipients},
            "notification": {"useAccountDefaults": "false", "reminders": {"reminderEnabled": "true" if req.reminder_days else "false",
                                                                        "reminderDelay": str(req.reminder_days or 3), "reminderFrequency": str(req.reminder_days or 3)},
                             "expirations": {"expireEnabled": "true", "expireAfter": str(max(1, (req.expires_at - datetime.now(UTC)).days)), "expireWarn": "2"}}}
    r = _api(req.tenant_id, c, "POST", "/envelopes", json=body)
    return r.json()["envelopeId"]


def void(db: Session, req: Any, reason: str | None) -> None:
    c = raw_config(db, req.tenant_id)
    _api(req.tenant_id, c, "PUT", f"/envelopes/{req.provider_ref}", json={"status": "voided", "voidedReason": (reason or "Annulé dans Doctasens AI")[:200]})


def sync(db: Session, req: Any) -> str | None:
    """Copy the envelope's progress onto the request; returns the new request status when it changed."""
    from app.services import signature_service

    c = raw_config(db, req.tenant_id)
    env = _api(req.tenant_id, c, "GET", f"/envelopes/{req.provider_ref}").json()
    status = env.get("status")
    req.provider_status = status
    rec = _api(req.tenant_id, c, "GET", f"/envelopes/{req.provider_ref}/recipients").json()
    by_email = {r.get("email", "").lower(): r for r in rec.get("signers") or []}
    signers = signature_service.signers_of(db, req)
    for s in signers:
        r = by_email.get(s.email.lower())
        if not r:
            continue
        if r.get("status") == "completed" and s.status != "signed":
            s.status, s.signed_at, s.typed_name = "signed", _dt(r.get("signedDateTime")), s.full_name
        elif r.get("status") == "declined" and s.status != "declined":
            s.status, s.declined_at, s.decline_reason = "declined", _dt(r.get("declinedDateTime")), (r.get("declinedReason") or "Refusé dans DocuSign")[:2000]
        elif r.get("deliveredDateTime") and not s.viewed_at:
            s.viewed_at = _dt(r.get("deliveredDateTime"))
    if status == "completed":
        pdf = _api(req.tenant_id, c, "GET", f"/envelopes/{req.provider_ref}/documents/combined", params={"certificate": "true"}).content
        signature_service.finalize_external(db, req, signers, pdf, provider="DocuSign")
        return "completed"
    if status == "declined":
        req.status = "declined"
        return "declined"
    if status == "voided":
        req.status = "cancelled"
        req.cancelled_reason = req.cancelled_reason or (env.get("voidedReason") or "Enveloppe annulée dans DocuSign")[:2000]
        return "cancelled"
    db.flush()
    return None


def _dt(v: str | None) -> datetime:
    if not v:
        return datetime.now(UTC)
    try:
        return datetime.fromisoformat(v.replace("Z", "+00:00")[:32])
    except ValueError:
        return datetime.now(UTC)
