"""Free public OCR: reads a small image/PDF, stores nothing, refuses unsupported files and abuse."""
from __future__ import annotations

import io

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont


def _png(text: str) -> bytes:
    img = Image.new("L", (1400, 300), 255)
    d = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("DejaVuSans-Bold.ttf", 64)
    except OSError:
        font = ImageFont.load_default()
    d.text((40, 100), text, fill=0, font=font)
    b = io.BytesIO()
    img.save(b, "PNG")
    return b.getvalue()


def test_public_ocr(client: TestClient) -> None:
    from app.core import rate_limit

    def reset() -> None:
        rate_limit.reset_local()
        for key in ("ocr-try:all", "ocr-try:testclient"):
            rate_limit.clear(key, 3600)
    reset()
    r = client.post("/api/v1/public/ocr-try", files={"file": ("f.png", _png("FACTURE 2026 ATLAS"), "image/png")})
    assert r.status_code == 200, r.text
    body = r.json()
    assert "FACTURE" in body["text"].upper() and body["ocr_used"] and body["seconds"] >= 0
    assert client.post("/api/v1/public/ocr-try", files={"file": ("x.exe", b"MZ\x90\x00binary", "application/octet-stream")}).status_code == 422
    assert client.post("/api/v1/public/ocr-try", files={"file": ("big.png", b"\x89PNG\r\n\x1a\n" + b"0" * (4 * 1024 * 1024), "image/png")}).status_code == 422
    codes = [client.post("/api/v1/public/ocr-try", files={"file": ("f.png", _png("A"), "image/png")}).status_code for _ in range(8)]
    assert 429 in codes
    reset()
