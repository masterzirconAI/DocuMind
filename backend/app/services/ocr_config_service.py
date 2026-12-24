"""OCR settings chosen by the Pilot: a platform default and optional per-tenant overrides.

* Platform default — ``system_settings['ocr.default']``; when absent, the bundled Tesseract engine (free, runs on
  our own servers, documents never leave the hosting).
* Tenant override — ``tenant_settings['ocr.provider']`` (written by the Pilot only).
* Monthly usage per tenant — ``tenant_settings['ocr.usage']`` (pages OCR'd per provider), to watch free quotas.

Secrets are Fernet-encrypted and never returned; a cloud provider is only saved after a successful live test.
"""

from __future__ import annotations

import tempfile
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from PIL import Image, ImageDraw, ImageFont
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import ValidationFailed
from app.models import SystemSetting, TenantSetting
from app.ocr.engine import OcrProvider, TesseractProvider
from app.ocr.providers import (
    AzureDocumentIntelligenceProvider,
    CustomHttpProvider,
    FallbackProvider,
    GoogleVisionProvider,
    OcrSpaceProvider,
)
from app.security import secrets as secret_box

DEFAULT_KEY, TENANT_KEY, USAGE_KEY = "ocr.default", "ocr.provider", "ocr.usage"

PROVIDERS: dict[str, dict[str, Any]] = {
    "tesseract": {"name": "Tesseract (inclus)", "cloud": False, "needs_key": False,
                  "description": "Moteur libre exécuté sur nos serveurs : gratuit, sans limite, aucun document ne quitte l'hébergement européen.",
                  "pricing": "Gratuit", "fields": []},
    "ocr_space": {"name": "OCR.space", "cloud": True, "needs_key": True,
                  "description": "API en ligne avec offre gratuite : 25 000 requêtes par mois, fichiers de 1 Mo au plus (offres payantes au-delà).",
                  "pricing": "Gratuit jusqu'à 25 000 requêtes / mois", "fields": ["engine"]},
    "azure_di": {"name": "Azure AI Document Intelligence", "cloud": True, "needs_key": True,
                 "description": "Modèle « Read » de Microsoft, très précis sur les documents scannés et l'écriture manuscrite. Région au choix (Europe possible).",
                 "pricing": "Niveau gratuit F0 : 500 pages / mois", "fields": ["endpoint"]},
    "google_vision": {"name": "Google Cloud Vision", "cloud": True, "needs_key": True,
                      "description": "Détection de texte dense (DOCUMENT_TEXT_DETECTION) de Google Cloud.",
                      "pricing": "1 000 pages gratuites / mois, puis payant", "fields": []},
    "custom_http": {"name": "API personnalisée", "cloud": True, "needs_key": False,
                    "description": "Tout autre fournisseur HTTPS : la page est envoyée en multipart, le texte est lu dans la réponse JSON.",
                    "pricing": "Selon le fournisseur", "fields": ["endpoint", "key_header", "json_path"]},
}


def builtin_default() -> dict[str, Any]:
    return {"provider": "tesseract", "languages": get_settings().ocr_languages, "auto_all": True, "fallback": True, "settings": {}}


def _get_system(db: Session) -> dict[str, Any] | None:
    row = db.scalar(select(SystemSetting).where(SystemSetting.key == DEFAULT_KEY))
    return dict(row.value) if row and isinstance(row.value, dict) else None


def _get_tenant(db: Session, tenant_id: uuid.UUID, key: str = TENANT_KEY) -> dict[str, Any] | None:
    row = db.scalar(select(TenantSetting).where(TenantSetting.tenant_id == tenant_id, TenantSetting.key == key))
    return dict(row.value) if row and isinstance(row.value, dict) else None


def platform_default(db: Session) -> dict[str, Any]:
    return {**builtin_default(), **(_get_system(db) or {})}


def tenant_override(db: Session, tenant_id: uuid.UUID) -> dict[str, Any] | None:
    return _get_tenant(db, tenant_id)


def effective(db: Session, tenant_id: uuid.UUID) -> dict[str, Any]:
    o = tenant_override(db, tenant_id)
    return {**platform_default(db), **o, "source": "tenant"} if o else {**platform_default(db), "source": "platform"}


def public(cfg: dict[str, Any] | None) -> dict[str, Any] | None:
    if cfg is None:
        return None
    return {k: v for k, v in cfg.items() if k != "secret_encrypted"} | {"has_secret": bool(cfg.get("secret_encrypted"))}


# ----------------------------------------------------------------------------------------------- validation
def validate_endpoint(url: str | None, *, required: bool) -> str | None:
    if not url:
        if required:
            raise ValidationFailed("L'adresse du service est obligatoire", code="ocr_endpoint_required")
        return None
    p = urlparse(url.strip())
    dev = get_settings().environment in ("development", "test")
    if p.scheme != "https" and not (dev and p.scheme == "http"):
        raise ValidationFailed("L'adresse du service doit être en HTTPS", code="ocr_endpoint_invalid")
    if not p.hostname:
        raise ValidationFailed("Adresse du service invalide", code="ocr_endpoint_invalid")
    if not dev:
        from app.services.webhook_service import _forbid_private

        try:
            _forbid_private(p.hostname)
        except ValidationFailed as exc:
            raise ValidationFailed("L'adresse ne peut pas viser un réseau privé ou local", code="ocr_endpoint_invalid") from exc
    return url.strip().rstrip("/")


def build(cfg: dict[str, Any], *, tenant_id: uuid.UUID | None = None, with_fallback: bool = True) -> OcrProvider | None:
    """Provider object for a configuration (``None`` when nothing usable is installed)."""
    langs = cfg.get("languages") or get_settings().ocr_languages
    tess = TesseractProvider(langs)
    tess_ok = tess if tess.is_available() else None
    pid = cfg.get("provider", "tesseract")
    if pid == "tesseract":
        return tess_ok
    s = cfg.get("settings") or {}
    key = secret_box.decrypt(cfg["secret_encrypted"]) if cfg.get("secret_encrypted") else None
    primary: OcrProvider
    if pid == "ocr_space":
        if not key:
            return tess_ok
        primary = OcrSpaceProvider(key, langs, engine=int(s.get("engine") or 2))
    elif pid == "azure_di":
        if not key or not s.get("endpoint"):
            return tess_ok
        primary = AzureDocumentIntelligenceProvider(s["endpoint"], key)
    elif pid == "google_vision":
        if not key:
            return tess_ok
        primary = GoogleVisionProvider(key, langs)
    elif pid == "custom_http":
        if not s.get("endpoint") or not s.get("json_path"):
            return tess_ok
        primary = CustomHttpProvider(s["endpoint"], key, s.get("key_header") or "Authorization", s["json_path"])
    else:
        return tess_ok
    if with_fallback and cfg.get("fallback", True) and tess_ok:
        return FallbackProvider(primary, tess_ok, str(tenant_id) if tenant_id else None)
    return primary


def provider_for(db: Session, tenant_id: uuid.UUID) -> tuple[OcrProvider | None, dict[str, Any]]:
    cfg = effective(db, tenant_id)
    return build(cfg, tenant_id=tenant_id), cfg


# --------------------------------------------------------------------------------------------------- testing
SAMPLE_WORDS = ["DOCTASENS", "FACTURE", "2026"]


def _sample_image(folder: Path) -> Path:
    img = Image.new("L", (1400, 420), 255)
    d = ImageDraw.Draw(img)
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont
    try:
        font = ImageFont.truetype("DejaVuSans-Bold.ttf", 72)
    except OSError:
        font = ImageFont.load_default(size=72)
    d.text((60, 60), "DOCTASENS FACTURE", fill=0, font=font)
    d.text((60, 220), "Test OCR 2026", fill=0, font=font)
    path = folder / "ocr-test.png"
    img.save(path)
    return path


def run_test(cfg: dict[str, Any]) -> dict[str, Any]:
    """OCR a generated sample with the provider alone (no fallback) and check the words come back."""
    provider = build(cfg, with_fallback=False)
    if provider is None:
        return {"status": "error", "detail": "Moteur indisponible sur ce serveur (binaire absent ou réglage incomplet).", "latency_ms": None}
    started = time.monotonic()
    try:
        with tempfile.TemporaryDirectory(prefix="ocr-test-") as tmp:
            page = provider.ocr_image(_sample_image(Path(tmp)), 1)
    except Exception as exc:  # noqa: BLE001
        return {"status": "error", "detail": str(exc)[:300] or type(exc).__name__, "latency_ms": int((time.monotonic() - started) * 1000)}
    latency = int((time.monotonic() - started) * 1000)
    found = [w for w in SAMPLE_WORDS if w.lower() in page.text.lower()]
    ok = len(found) >= 2
    return {"status": "ok" if ok else "error", "latency_ms": latency, "excerpt": page.text[:160],
            "detail": None if ok else "Le texte de test n'a pas été reconnu correctement."}


# ------------------------------------------------------------------------------------------------- persistence
def prepare(body: dict[str, Any], previous: dict[str, Any] | None) -> dict[str, Any]:
    """Validate a submitted configuration and merge the secret (kept when not re-entered)."""
    pid = body["provider"]
    meta = PROVIDERS.get(pid)
    if meta is None:
        raise ValidationFailed("Fournisseur OCR inconnu", code="ocr_unknown_provider")
    s = dict(body.get("settings") or {})
    clean: dict[str, Any] = {}
    if pid in ("azure_di", "custom_http"):
        clean["endpoint"] = validate_endpoint(s.get("endpoint"), required=True)
    if pid == "ocr_space":
        clean["engine"] = 1 if int(s.get("engine") or 2) == 1 else 2
    if pid == "custom_http":
        clean["key_header"] = (s.get("key_header") or "Authorization")[:60]
        if not s.get("json_path"):
            raise ValidationFailed("Indiquez où lire le texte dans la réponse (chemin JSON)", code="ocr_json_path_required")
        clean["json_path"] = str(s["json_path"])[:200]
    cfg: dict[str, Any] = {"provider": pid, "languages": body.get("languages") or get_settings().ocr_languages,
                           "auto_all": bool(body.get("auto_all", True)), "fallback": bool(body.get("fallback", True)), "settings": clean}
    secret = (body.get("secret") or "").strip()
    if secret:
        cfg["secret_encrypted"], cfg["secret_hint"] = secret_box.encrypt(secret), secret_box.hint(secret)
    elif previous and previous.get("provider") == pid and previous.get("secret_encrypted") and not body.get("clear_secret"):
        cfg["secret_encrypted"], cfg["secret_hint"] = previous["secret_encrypted"], previous.get("secret_hint")
    if meta["needs_key"] and not cfg.get("secret_encrypted"):
        raise ValidationFailed("La clé d'API de ce fournisseur est obligatoire", code="ocr_secret_required")
    return cfg


def save_default(db: Session, cfg: dict[str, Any]) -> None:
    row = db.scalar(select(SystemSetting).where(SystemSetting.key == DEFAULT_KEY))
    if row is None:
        db.add(SystemSetting(key=DEFAULT_KEY, value=cfg))
    else:
        row.value = cfg


def save_tenant(db: Session, tenant_id: uuid.UUID, cfg: dict[str, Any] | None) -> None:
    row = db.scalar(select(TenantSetting).where(TenantSetting.tenant_id == tenant_id, TenantSetting.key == TENANT_KEY))
    if cfg is None:
        if row is not None:
            db.delete(row)
        return
    if row is None:
        db.add(TenantSetting(tenant_id=tenant_id, key=TENANT_KEY, value=cfg))
    else:
        row.value = cfg


def record_usage(db: Session, tenant_id: uuid.UUID, provider: str, pages: int) -> None:
    if pages <= 0:
        return
    month = datetime.now(UTC).strftime("%Y-%m")
    row = db.scalar(select(TenantSetting).where(TenantSetting.tenant_id == tenant_id, TenantSetting.key == USAGE_KEY))
    value = dict(row.value) if row and isinstance(row.value, dict) else {}
    m = dict(value.get(month) or {})
    m[provider] = int(m.get(provider, 0)) + pages
    value = {k: v for k, v in value.items() if k >= f"{int(month[:4]) - 1}{month[4:]}"}  # keep 12 months
    value[month] = m
    if row is None:
        db.add(TenantSetting(tenant_id=tenant_id, key=USAGE_KEY, value=value))
    else:
        row.value = value


def usage(db: Session, tenant_id: uuid.UUID) -> dict[str, int]:
    month = datetime.now(UTC).strftime("%Y-%m")
    return dict((_get_tenant(db, tenant_id, USAGE_KEY) or {}).get(month) or {})


def stamp_test(cfg: dict[str, Any], result: dict[str, Any]) -> dict[str, Any]:
    return {**cfg, "last_test": {"status": result["status"], "at": datetime.now(UTC).isoformat(), "latency_ms": result.get("latency_ms"),
                                 "detail": result.get("detail")}}
