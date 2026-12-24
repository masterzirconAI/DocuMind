"""Cloud and custom OCR providers, interchangeable with the bundled Tesseract engine.

Every provider implements :class:`app.ocr.engine.OcrProvider` (one page image in, ``PageText`` out), so the
extraction pipeline never depends on a vendor. Credentials are passed in already decrypted and are never logged.
"""

from __future__ import annotations

import base64
import io
import time
from pathlib import Path
from typing import Any

import httpx
from PIL import Image

from app.core.logging import get_logger
from app.ocr.engine import OcrProvider, PageText

log = get_logger(__name__)
TIMEOUT = httpx.Timeout(60.0, connect=10.0)

# Tesseract language codes → vendor codes
_OCRSPACE_LANG = {"fra": "fre", "eng": "eng", "deu": "ger", "spa": "spa", "ita": "ita", "por": "por", "nld": "dut", "ara": "ara"}
_ISO2 = {"fra": "fr", "eng": "en", "deu": "de", "spa": "es", "ita": "it", "por": "pt", "nld": "nl", "ara": "ar"}


class OcrProviderError(RuntimeError):
    """The provider answered with an error (credentials, quota, file refused…)."""


def _jpeg_under(path: Path, max_bytes: int) -> bytes:
    """Re-encode a page image as JPEG under ``max_bytes`` (free OCR tiers cap the upload size)."""
    with Image.open(path) as opened:
        im: Image.Image = opened.convert("L") if opened.mode not in ("L", "RGB") else opened
        scale, quality = 1.0, 85
        while True:
            w, h = int(im.width * scale), int(im.height * scale)
            frame = im.resize((w, h)) if scale < 1 else im
            buf = io.BytesIO()
            frame.save(buf, "JPEG", quality=quality, optimize=False)
            data = buf.getvalue()
            if len(data) <= max_bytes or (scale < 0.35 and quality <= 50):
                return data
            if quality > 60:
                quality -= 10
            else:
                scale *= 0.8


def _retrying(fn: Any, attempts: int = 3) -> Any:
    for i in range(attempts):
        try:
            return fn()
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code in (429, 500, 502, 503, 504) and i < attempts - 1:
                time.sleep(1.5 * (i + 1))
                continue
            raise OcrProviderError(f"HTTP {exc.response.status_code}") from exc
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            if i < attempts - 1:
                time.sleep(1.5 * (i + 1))
                continue
            raise OcrProviderError(f"unreachable ({type(exc).__name__})") from exc
    raise OcrProviderError("no answer")


class OcrSpaceProvider(OcrProvider):
    """OCR.space — free key: 25 000 requests / month, 1 MB per file (paid plans lift the limits)."""

    name = "ocr_space"

    def __init__(self, api_key: str, languages: str, engine: int = 2, endpoint: str = "https://api.ocr.space/parse/image",
                 max_bytes: int = 1_000_000) -> None:
        self.api_key, self.engine, self.endpoint, self.max_bytes = api_key, engine, endpoint, max_bytes
        first = (languages.split("+") or ["fra"])[0]
        self.language = _OCRSPACE_LANG.get(first, "eng")

    def ocr_image(self, image_path: Path, page_number: int) -> PageText:
        data = _jpeg_under(image_path, self.max_bytes)

        def call() -> dict:
            r = httpx.post(self.endpoint, headers={"apikey": self.api_key}, timeout=TIMEOUT,
                           data={"language": self.language, "OCREngine": str(self.engine), "scale": "true", "isTable": "false"},
                           files={"file": (f"page{page_number}.jpg", data, "image/jpeg")})
            r.raise_for_status()
            return r.json()

        body = _retrying(call)
        if body.get("IsErroredOnProcessing"):
            msg = body.get("ErrorMessage") or body.get("ErrorDetails") or "error"
            raise OcrProviderError(f"OCR.space: {msg if isinstance(msg, str) else '; '.join(map(str, msg))}"[:300])
        results = body.get("ParsedResults") or []
        text = "\n".join((r.get("ParsedText") or "").strip() for r in results).strip()
        return PageText(page_number, text, self.name, None)


class AzureDocumentIntelligenceProvider(OcrProvider):
    """Azure AI Document Intelligence, model ``prebuilt-read`` (free F0 tier: 500 pages / month)."""

    name = "azure_di"

    def __init__(self, endpoint: str, api_key: str, api_version: str = "2024-11-30") -> None:
        self.endpoint, self.api_key, self.api_version = endpoint.rstrip("/"), api_key, api_version

    def ocr_image(self, image_path: Path, page_number: int) -> PageText:
        url = f"{self.endpoint}/documentintelligence/documentModels/prebuilt-read:analyze?api-version={self.api_version}"
        headers = {"Ocp-Apim-Subscription-Key": self.api_key}

        def submit() -> str:
            r = httpx.post(url, headers={**headers, "Content-Type": "application/octet-stream"}, content=image_path.read_bytes(), timeout=TIMEOUT)
            r.raise_for_status()
            loc = r.headers.get("operation-location")
            if not loc:
                raise OcrProviderError("Azure: no operation-location")
            return loc

        loc = _retrying(submit)
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline:
            r = httpx.get(loc, headers=headers, timeout=TIMEOUT)
            if r.status_code == 429:
                time.sleep(2)
                continue
            r.raise_for_status()
            body = r.json()
            status = body.get("status")
            if status == "succeeded":
                res = body.get("analyzeResult") or {}
                words = [w for p in res.get("pages", []) for w in p.get("words", [])]
                confs = [w["confidence"] for w in words if isinstance(w.get("confidence"), int | float)]
                return PageText(page_number, (res.get("content") or "").strip(), self.name,
                                round(sum(confs) / len(confs), 4) if confs else None)
            if status == "failed":
                raise OcrProviderError("Azure: analysis failed")
            time.sleep(1.0)
        raise OcrProviderError("Azure: analysis timed out")


class GoogleVisionProvider(OcrProvider):
    """Google Cloud Vision ``DOCUMENT_TEXT_DETECTION`` (first 1 000 units / month free)."""

    name = "google_vision"

    def __init__(self, api_key: str, languages: str, endpoint: str = "https://vision.googleapis.com/v1/images:annotate") -> None:
        self.api_key, self.endpoint = api_key, endpoint
        self.hints = [_ISO2[c] for c in languages.split("+") if c in _ISO2]

    def ocr_image(self, image_path: Path, page_number: int) -> PageText:
        payload = {"requests": [{"image": {"content": base64.b64encode(image_path.read_bytes()).decode()},
                                 "features": [{"type": "DOCUMENT_TEXT_DETECTION"}], "imageContext": {"languageHints": self.hints}}]}

        def call() -> dict:
            r = httpx.post(self.endpoint, params={"key": self.api_key}, json=payload, timeout=TIMEOUT)
            r.raise_for_status()
            return r.json()

        body = _retrying(call)
        resp = (body.get("responses") or [{}])[0]
        if "error" in resp:
            raise OcrProviderError(f"Google Vision: {resp['error'].get('message', 'error')}"[:300])
        full = resp.get("fullTextAnnotation") or {}
        confs = [b.get("confidence") for p in full.get("pages", []) for b in p.get("blocks", []) if isinstance(b.get("confidence"), int | float)]
        return PageText(page_number, (full.get("text") or "").strip(), self.name, round(sum(confs) / len(confs), 4) if confs else None)


class CustomHttpProvider(OcrProvider):
    """Any HTTPS OCR service: the page is sent as multipart ``file``; the text is read at a JSON path (``a.b.0.c``)."""

    name = "custom_http"

    def __init__(self, endpoint: str, api_key: str | None, key_header: str, json_path: str, field_name: str = "file") -> None:
        self.endpoint, self.api_key, self.key_header, self.json_path, self.field_name = endpoint, api_key, key_header, json_path, field_name

    def ocr_image(self, image_path: Path, page_number: int) -> PageText:
        headers = {self.key_header: self.api_key} if self.api_key and self.key_header else {}

        def call() -> Any:
            r = httpx.post(self.endpoint, headers=headers, timeout=TIMEOUT, follow_redirects=False,
                           files={self.field_name: (image_path.name, image_path.read_bytes(), "image/png")})
            r.raise_for_status()
            return r.json()

        node: Any = _retrying(call)
        for part in [p for p in self.json_path.split(".") if p]:
            if isinstance(node, list) and part.isdigit() and int(part) < len(node):
                node = node[int(part)]
            elif isinstance(node, dict) and part in node:
                node = node[part]
            else:
                raise OcrProviderError(f"Réponse inattendue : chemin « {self.json_path} » introuvable")
        if not isinstance(node, str):
            raise OcrProviderError("Le chemin JSON ne désigne pas un texte")
        return PageText(page_number, node.strip(), self.name, None)


class FallbackProvider(OcrProvider):
    """Primary provider with a logged fallback (never a silent switch)."""

    def __init__(self, primary: OcrProvider, secondary: OcrProvider, tenant_id: str | None = None) -> None:
        self.primary, self.secondary, self.tenant_id = primary, secondary, tenant_id
        self.name = primary.name
        self.fallbacks = 0

    def is_available(self) -> bool:
        return self.primary.is_available() or self.secondary.is_available()

    def ocr_image(self, image_path: Path, page_number: int) -> PageText:
        try:
            return self.primary.ocr_image(image_path, page_number)
        except Exception as exc:  # noqa: BLE001 - any provider failure → documented fallback
            self.fallbacks += 1
            log.warning("ocr_fallback", extra={"tenant_id": self.tenant_id, "provider": self.primary.name,
                                               "fallback": self.secondary.name, "error": str(exc)[:200]})
            page = self.secondary.ocr_image(image_path, page_number)
            page.method = f"{self.secondary.name}_fallback"
            return page
