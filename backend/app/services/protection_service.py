"""Protected document types: copies handed out (download, preview) are made hard to OCR and carry an invisible
fingerprint that names the download.

What this does, honestly: each page is rasterised, slightly warped, crossed by faint strokes and given a textured
background. People read it normally; OCR engines (Tesseract and similar) lose most of the text, which stops casual
bulk extraction and indexing elsewhere. It cannot make text unreadable to every OCR: a determined person can retype,
clean or re-photograph a page. The fingerprint (a code hidden in the pixels plus the PDF metadata) identifies the
download a leaked copy came from, as long as the file was not re-encoded or printed. The original stays intact in the GED
and is what the GED itself indexes and searches."""
from __future__ import annotations

import io
import random
import secrets
import shutil
import subprocess
import tempfile
import uuid
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ValidationFailed
from app.models import DocumentType, TenantSetting

KEY = "protection.types"
MAGIC = 0xD0C7
MAX_PAGES = 60


def config(db: Session, tenant_id: uuid.UUID) -> dict[str, dict[str, Any]]:
    v = db.scalar(select(TenantSetting.value).where(TenantSetting.tenant_id == tenant_id, TenantSetting.key == KEY))
    return dict(v) if isinstance(v, dict) else {}


def rule_for(db: Session, tenant_id: uuid.UUID, type_id: uuid.UUID | None) -> dict[str, Any] | None:
    if type_id is None:
        return None
    r = config(db, tenant_id).get(str(type_id))
    return r if r and (r.get("anti_ocr") or r.get("fingerprint")) else None


def save(db: Session, tenant_id: uuid.UUID, type_id: uuid.UUID, rule: dict[str, Any] | None) -> dict[str, Any]:
    dtype = db.get(DocumentType, type_id)
    if dtype is None or dtype.tenant_id != tenant_id:
        raise ValidationFailed("Type documentaire inconnu")
    cur = config(db, tenant_id)
    if not rule or not (rule.get("anti_ocr") or rule.get("fingerprint")):
        cur.pop(str(type_id), None)
    else:
        cur[str(type_id)] = {"anti_ocr": bool(rule.get("anti_ocr")), "fingerprint": bool(rule.get("fingerprint", True)),
                             "level": rule.get("level") if rule.get("level") in ("light", "strong") else "light",
                             "watermark": str(rule.get("watermark") or "")[:80]}
    row = db.scalar(select(TenantSetting).where(TenantSetting.tenant_id == tenant_id, TenantSetting.key == KEY))
    if row is None:
        db.add(TenantSetting(tenant_id=tenant_id, key=KEY, value=cur))
    else:
        row.value = cur
    db.flush()
    return cur


def new_code() -> int:
    return secrets.randbits(48)


# ------------------------------------------------------------------ fingerprint in pixels
def _bits(code: int) -> list[int]:
    word = (MAGIC << 48) | code
    return [(word >> (63 - i)) & 1 for i in range(64)]


def embed(img: Any, code: int) -> Any:
    """Hide a 64-bit word in the blue channel's lowest bit, tiled 8×8 blocks across the page (survives cropping, not JPEG)."""
    img = img.convert("RGB")
    px = img.load()
    bits = _bits(code)
    w, h = img.size
    for y in range(0, h - h % 8):
        for x in range(0, w - w % 8):
            b = bits[(y % 8) * 8 + (x % 8)]
            r, g, bl = px[x, y]
            px[x, y] = (r, g, (bl & ~1) | b)
    return img


def extract(img: Any) -> int | None:
    img = img.convert("RGB")
    px = img.load()
    w, h = img.size
    votes = [[0, 0] for _ in range(64)]
    for y in range(0, min(h - h % 8, 800)):
        for x in range(0, min(w - w % 8, 800)):
            votes[(y % 8) * 8 + (x % 8)][px[x, y][2] & 1] += 1
    word = 0
    for v in votes:
        word = (word << 1) | (1 if v[1] > v[0] else 0)
    return word & ((1 << 48) - 1) if word >> 48 == MAGIC else None


# ------------------------------------------------------------------ anti-OCR treatment
def _words(gray: Any) -> list[tuple[int, int, int, int]]:
    """Word boxes found by projection profiles (dark-pixel rows → lines, column gaps → words). No OCR needed."""
    from PIL import Image

    dark = gray.point(lambda v: 255 if v < 140 else 0).convert("F")  # float, so one ink pixel still counts
    w, h = dark.size
    rows = [v > 0 for v in dark.resize((1, h), Image.BOX).getdata()]  # mean of each row: > 0 = some ink
    boxes: list[tuple[int, int, int, int]] = []
    y = 0
    while y < h:
        if not rows[y]:
            y += 1
            continue
        y0 = y
        while y < h and rows[y]:
            y += 1
        band = dark.crop((0, y0, w, y))
        cols = [v > 0 for v in band.resize((w, 1), Image.BOX).getdata()]
        gap = max(4, (y - y0) // 3)
        x = 0
        while x < w:
            if not cols[x]:
                x += 1
                continue
            x0, last = x, x
            while x < w and (cols[x] or x - last < gap):
                if cols[x]:
                    last = x
                x += 1
            boxes.append((x0, y0, last + 1, y))
    return boxes


def _treat(img: Any, level: str, seed: int, watermark: str) -> Any:
    """Each word is turned and shifted on its own and the page gets a background of faint letter-like decoys.
    A reader follows the text easily; OCR engines expect straight, evenly spaced lines and lose much of it."""
    from PIL import Image, ImageDraw, ImageFont

    rnd = random.Random(seed)
    gray = img.convert("L")
    w, h = gray.size
    strong = level == "strong"
    out = Image.new("L", (w, h), 255)
    for x0, y0, x1, y1 in _words(gray):
        word = gray.crop((x0, y0, x1, y1))
        if (x1 - x0) * (y1 - y0) > w * h / 6:  # a picture, not a word: keep as is
            out.paste(word, (x0, y0))
            continue
        ang = rnd.uniform(-1, 1) * (6.5 if strong else 4.5)
        rot = word.rotate(ang, resample=Image.BICUBIC, expand=True, fillcolor=255)
        dy = rnd.randint(-1, 1) * max(1, (y1 - y0) // (5 if strong else 7))
        mask = rot.point(lambda v: 255 if v < 250 else 0)
        out.paste(rot, (x0 - (rot.width - word.width) // 2, y0 + dy - (rot.height - word.height) // 2), mask)
    img = out.convert("RGB")
    d = ImageDraw.Draw(img, "RGBA")
    try:
        font = ImageFont.load_default(size=max(10, w // 95))
    except TypeError:  # old Pillow
        font = ImageFont.load_default()
    alphabet = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
    n = int(w * h / (2600 if not strong else 1300))
    for _ in range(n):  # decoy letters: pale for a reader, characters all the same for an OCR engine
        d.text((rnd.randrange(w), rnd.randrange(h)), rnd.choice(alphabet), font=font,
               fill=(110, 110, 130, rnd.randint(70, 110) if strong else rnd.randint(55, 85)))
    for _ in range(int(h / (45 if strong else 70))):  # faint strokes across baselines
        y0 = rnd.randrange(h)
        d.line((0, y0, w, y0 + rnd.randint(-h // 25, h // 25)), fill=(80, 80, 100, rnd.randint(50, 80)), width=max(1, w // 1000))
    if watermark:
        for i in range(-1, int(h / 260) + 1):
            d.text((rnd.randint(0, 120), i * 260 + 90), (watermark + "    ") * 8, font=font, fill=(120, 120, 140, 50))
    return img


def _pages(data: bytes, mime: str, dpi: int) -> list[Any]:
    from PIL import Image

    if mime.startswith("image/"):
        im = Image.open(io.BytesIO(data))
        frames = []
        for i in range(min(getattr(im, "n_frames", 1), MAX_PAGES)):
            im.seek(i)
            frames.append(im.convert("RGB"))
        return frames
    if mime != "application/pdf" or shutil.which("pdftoppm") is None:
        raise ValidationFailed("Ce format ne peut pas être protégé", code="protection_unsupported")
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "in.pdf"
        src.write_bytes(data)
        subprocess.run(["pdftoppm", "-r", str(dpi), "-png", "-l", str(MAX_PAGES), str(src), str(Path(tmp) / "p")],  # noqa: S603, S607
                       check=True, capture_output=True, timeout=180)
        files = sorted(Path(tmp).glob("p*.png"))
        return [Image.open(f).convert("RGB") for f in files]


def protect(data: bytes, mime: str, rule: dict[str, Any], code: int) -> bytes:
    """Return a protected PDF of the document (anti-OCR treatment and / or fingerprint)."""
    level = rule.get("level") or "light"
    pages = _pages(data, mime, 150 if level == "light" else 120)
    done = []
    for i, page in enumerate(pages):
        if rule.get("anti_ocr"):
            page = _treat(page, level, code + i, rule.get("watermark") or "")
        if rule.get("fingerprint"):
            page = embed(page, code)
        done.append(page)
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas

    dpi = 150 if level == "light" else 120
    out = io.BytesIO()
    c = canvas.Canvas(out, pageCompression=1)  # images stored losslessly (Flate), so the pixel fingerprint survives
    c.setTitle("Document protégé")
    c.setKeywords(f"dsfp:{code:012x}")
    c.setProducer("Doctasens AI")
    for page in done:
        w, h = page.size[0] * 72 / dpi, page.size[1] * 72 / dpi
        c.setPageSize((w, h))
        c.drawImage(ImageReader(page), 0, 0, w, h)
        c.showPage()
    c.save()
    return out.getvalue()


def trace(data: bytes, mime: str) -> int | None:
    """Read the fingerprint back from a copy found elsewhere (PDF metadata first, then pixels)."""
    if mime == "application/pdf":
        import re

        m = re.search(rb"dsfp:([0-9a-f]{12})", data)
        if m:
            return int(m.group(1), 16)
        try:
            from pypdf import PdfReader

            imgs = PdfReader(io.BytesIO(data)).pages[0].images
            return extract(imgs[0].image) if imgs else None
        except Exception:  # noqa: BLE001
            return None
    try:
        return extract(_pages(data, mime, 150)[0])
    except Exception:  # noqa: BLE001
        return None
