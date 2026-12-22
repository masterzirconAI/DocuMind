"""E-mails in each organisation's colours: sender name, reply-to and company logo, plus a Doctasens AI QR code.

Every e-mail is sent as text + HTML. The HTML carries, as inline images (CID, which mail clients display, unlike
data: URIs): the organisation's logo as a signature, and a QR code with the Doctasens AI mark in its centre that
opens the public "About" page. The sending address stays the platform's (SPF/DKIM); only the display name changes.
"""

from __future__ import annotations

import base64
import hashlib
import html
import io
import re
import uuid
from dataclasses import dataclass
from functools import lru_cache

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ValidationFailed
from app.models import Tenant, TenantSetting

KEY = "branding.email"
ABOUT_URL = "https://doctasensAI.zirconai.fr/About"
MAX_LOGO_BYTES = 1024 * 1024


@dataclass
class Branding:
    tenant_name: str | None
    sender_name: str | None
    reply_to: str | None
    logo_png: bytes | None

    @property
    def display_name(self) -> str:
        return (self.sender_name or self.tenant_name or "Doctasens AI").strip()


def _row(db: Session, tenant_id: uuid.UUID) -> TenantSetting | None:
    return db.scalar(select(TenantSetting).where(TenantSetting.tenant_id == tenant_id, TenantSetting.key == KEY))


def load(db: Session, tenant_id: uuid.UUID) -> Branding:
    t = db.get(Tenant, tenant_id)
    row = _row(db, tenant_id)
    v = dict(row.value) if row and isinstance(row.value, dict) else {}
    logo = base64.b64decode(v["logo_png_b64"]) if v.get("logo_png_b64") else None
    return Branding(tenant_name=t.name if t else None, sender_name=v.get("sender_name") or None,
                    reply_to=v.get("reply_to") or None, logo_png=logo)


def load_any(tenant_id: object | None) -> Branding | None:
    """For senders outside a request (workers): own bypass session, never raises."""
    if not tenant_id:
        return None
    from app.database.session import session_scope

    try:
        with session_scope(bypass_rls=True) as db:
            return load(db, uuid.UUID(str(tenant_id)))
    except Exception:  # noqa: BLE001 - branding must never block an e-mail
        return None


def view(db: Session, tenant_id: uuid.UUID) -> dict:
    b = load(db, tenant_id)
    return {"tenant_name": b.tenant_name, "sender_name": b.sender_name, "reply_to": b.reply_to,
            "display_name": b.display_name, "has_logo": b.logo_png is not None,
            "logo_data_url": f"data:image/png;base64,{base64.b64encode(b.logo_png).decode()}" if b.logo_png else None,
            "about_url": ABOUT_URL}


def _save(db: Session, tenant_id: uuid.UUID, patch: dict) -> None:
    row = _row(db, tenant_id)
    v = dict(row.value) if row and isinstance(row.value, dict) else {}
    v.update(patch)
    v = {k: val for k, val in v.items() if val not in (None, "")}
    if row is None:
        db.add(TenantSetting(tenant_id=tenant_id, key=KEY, value=v))
    else:
        row.value = v
    db.flush()


def save_identity(db: Session, tenant_id: uuid.UUID, *, sender_name: str | None, reply_to: str | None) -> dict:
    name = (sender_name or "").strip()
    if len(name) > 80 or any(c in name for c in '<>"\r\n'):
        raise ValidationFailed("Sender name: 80 characters at most, without < > or quotes", code="invalid_sender_name")
    reply = (reply_to or "").strip()
    if reply and not re.fullmatch(r"[^@\s<>]+@[^@\s<>]+\.[^@\s<>]+", reply):
        raise ValidationFailed("Invalid reply-to address", code="invalid_reply_to")
    _save(db, tenant_id, {"sender_name": name or None, "reply_to": reply or None})
    return view(db, tenant_id)


def save_logo(db: Session, tenant_id: uuid.UUID, data: bytes) -> dict:
    """Accept PNG / JPEG / WebP up to 1 MB; re-encode to a small PNG (≤ 480×160) so nothing else travels in e-mails."""
    if len(data) > MAX_LOGO_BYTES:
        raise ValidationFailed("The logo must be 1 MB or less", code="logo_too_large")
    from PIL import Image, UnidentifiedImageError

    try:
        img = Image.open(io.BytesIO(data))
        if img.format not in {"PNG", "JPEG", "WEBP"}:
            raise ValidationFailed("Use a PNG, JPEG or WebP image", code="logo_format")
        img.load()
    except (UnidentifiedImageError, OSError) as exc:
        raise ValidationFailed("This file is not a readable image", code="logo_format") from exc
    img = img.convert("RGBA")
    img.thumbnail((480, 160), Image.LANCZOS)
    out = io.BytesIO()
    img.save(out, "PNG", optimize=True)
    _save(db, tenant_id, {"logo_png_b64": base64.b64encode(out.getvalue()).decode(),
                          "logo_sha256": hashlib.sha256(out.getvalue()).hexdigest()})
    return view(db, tenant_id)


def clear_logo(db: Session, tenant_id: uuid.UUID) -> dict:
    _save(db, tenant_id, {"logo_png_b64": None, "logo_sha256": None})
    return view(db, tenant_id)


# ------------------------------------------------------------------ images
@lru_cache(maxsize=1)
def doctasens_mark_png(size: int = 256) -> bytes:
    """The Doctasens AI mark (tile, page, tree of meaning), drawn with Pillow at 4× then downscaled."""
    from PIL import Image, ImageDraw

    S = size * 4
    u = S / 64  # the SVG mark is designed on a 64-unit grid
    tile = Image.new("RGBA", (S, S))
    grad = Image.new("RGBA", (S, S))
    gd = ImageDraw.Draw(grad)
    stops = [(0, (37, 99, 235)), (0.55, (79, 70, 229)), (1, (124, 58, 237))]
    for i in range(2 * S):
        t = i / (2 * S)
        for (t0, c0), (t1, c1) in zip(stops, stops[1:], strict=False):
            if t0 <= t <= t1:
                f = (t - t0) / (t1 - t0)
                col = tuple(int(c0[k] + (c1[k] - c0[k]) * f) for k in range(3))
                break
        gd.line([(i, 0), (0, i)], fill=(*col, 255), width=2)
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, S - 1, S - 1], radius=int(17 * u), fill=255)
    tile.paste(grad, (0, 0), mask)
    d = ImageDraw.Draw(tile)
    d.polygon([(14 * u, 14 * u), (37 * u, 10 * u), (50 * u, 23 * u), (50 * u, 54 * u), (14 * u, 54 * u)], fill=(255, 255, 255))
    d.rounded_rectangle([14 * u, 10 * u, 50 * u, 54 * u], radius=int(4 * u), fill=(255, 255, 255))
    d.polygon([(37 * u, 10 * u), (50 * u, 23 * u), (37 * u, 23 * u)], fill=(199, 210, 254))
    ink = (79, 70, 229)
    d.line([(32 * u, 48 * u), (32 * u, 37 * u)], fill=ink, width=int(3.2 * u))
    for x, y in [(22.5, 29.5), (27, 23), (32, 19.5), (37, 23), (41.5, 29.5)]:
        d.line([(32 * u, 37 * u), (x * u, y * u)], fill=ink, width=int(2.2 * u))
    for (x, y), col in zip([(22.5, 29.5), (27, 23), (32, 19.5), (37, 23), (41.5, 29.5)],
                           [(37, 99, 235), (59, 91, 219), (79, 70, 229), (103, 65, 217), (124, 58, 237)], strict=True):
        r = 3.4 * u
        d.ellipse([x * u - r, y * u - r, x * u + r, y * u + r], fill=col)
    out = io.BytesIO()
    tile.resize((size, size), Image.LANCZOS).save(out, "PNG")
    return out.getvalue()


def _font(size: int):  # noqa: ANN202
    from PIL import ImageFont

    for path in ("/usr/share/fonts/opentype/inter/Inter-SemiBold.otf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"):
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default()


@lru_cache(maxsize=1)
def about_qr_png() -> bytes:
    """QR code (high error correction) to the About page, the Doctasens AI mark in its centre, caption below."""
    import qrcode
    from PIL import Image, ImageDraw

    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_H, box_size=10, border=2)
    qr.add_data(ABOUT_URL)
    qr.make(fit=True)
    code = qr.make_image(fill_color=(30, 27, 75), back_color="white").convert("RGBA")
    w = code.width
    logo_size = int(w * 0.24)
    plate = Image.new("RGBA", (logo_size + 16, logo_size + 16), (255, 255, 255, 255))
    mark = Image.open(io.BytesIO(doctasens_mark_png())).resize((logo_size, logo_size), Image.LANCZOS)
    plate.paste(mark, (8, 8), mark)
    code.paste(plate, ((w - plate.width) // 2, (w - plate.height) // 2))
    caption_h = int(w * 0.16)
    canvas = Image.new("RGBA", (w, w + caption_h), (255, 255, 255, 255))
    canvas.paste(code, (0, 0))
    d = ImageDraw.Draw(canvas)
    f = _font(int(caption_h * 0.5))
    text = "Doctasens AI"
    tw = d.textlength(text, font=f)
    d.text(((w - tw) / 2, w + caption_h * 0.12), text, font=f, fill=(79, 70, 229))
    out = io.BytesIO()
    canvas.convert("RGB").save(out, "PNG", optimize=True)
    return out.getvalue()


# ------------------------------------------------------------------ rendering
_URL = re.compile(r"(https?://[^\s<]+)")


def _paragraphs(text: str) -> str:
    out = []
    for block in re.split(r"\n{2,}", text.strip()):
        esc = html.escape(block)
        esc = _URL.sub(lambda m: f'<a href="{m.group(1)}" style="color:#4f46e5;text-decoration:underline">{m.group(1)}</a>', esc)
        out.append(f'<p style="margin:0 0 14px;line-height:1.6">{esc.replace(chr(10), "<br>")}</p>')
    return "".join(out)


def render(subject: str, text: str, branding: Branding | None, *, inline_src: dict[str, str] | None = None) -> str:
    """HTML body. ``inline_src`` maps image names ("logo", "qr") to their src: "cid:…" for sending, data: for preview."""
    src = inline_src or {}
    name = html.escape(branding.display_name if branding else "Doctasens AI")
    has_logo = bool(branding and branding.logo_png and "logo" in src)
    header = (f'<img src="{src["logo"]}" alt="{name}" style="max-height:48px;max-width:220px;display:block">' if has_logo
              else f'<span style="font-size:18px;font-weight:600;color:#1e1b4b">{name}</span>')
    signature = (f'<img src="{src["logo"]}" alt="" style="max-height:36px;max-width:160px;display:block;margin-top:6px">'
                 if has_logo else "")
    return f"""<!doctype html><html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>{html.escape(subject)}</title></head>
<body style="margin:0;background:#f4f5fb;font-family:Inter,Segoe UI,Helvetica,Arial,sans-serif;color:#1f2937">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#f4f5fb;padding:28px 12px"><tr><td align="center">
<table role="presentation" width="600" cellpadding="0" cellspacing="0" style="max-width:600px;width:100%;background:#ffffff;border-radius:16px;overflow:hidden;border:1px solid #e5e7f0">
<tr><td style="height:4px;background:linear-gradient(90deg,#2563eb,#4f46e5,#7c3aed);background-color:#4f46e5"></td></tr>
<tr><td style="padding:24px 32px 8px">{header}</td></tr>
<tr><td style="padding:8px 32px 8px;font-size:15px">{_paragraphs(text)}
<div style="margin-top:22px;padding-top:14px;border-top:1px solid #eef0f6;font-size:14px;color:#374151">— {name}{signature}</div></td></tr>
<tr><td style="padding:20px 32px 26px;background:#fafbff;border-top:1px solid #eef0f6">
<table role="presentation" cellpadding="0" cellspacing="0" width="100%"><tr>
<td width="96" valign="middle"><a href="{ABOUT_URL}"><img src="{src.get('qr', '')}" width="88" alt="QR code Doctasens AI" style="display:block;border-radius:8px"></a></td>
<td valign="middle" style="padding-left:14px;font-size:12px;line-height:1.5;color:#6b7280">
Envoyé avec <a href="{ABOUT_URL}" style="color:#4f46e5;font-weight:600;text-decoration:none">Doctasens AI</a>, la GED intelligente de ZirconAI.<br>
Scannez le code pour découvrir la plateforme. Données hébergées en Europe, sous RGPD.</td></tr></table>
</td></tr></table></td></tr></table></body></html>"""


def preview(db: Session, tenant_id: uuid.UUID) -> str:
    b = load(db, tenant_id)
    src = {"qr": f"data:image/png;base64,{base64.b64encode(about_qr_png()).decode()}"}
    if b.logo_png:
        src["logo"] = f"data:image/png;base64,{base64.b64encode(b.logo_png).decode()}"
    sample = ("Bonjour Léa,\n\nUn document attend votre validation : « Contrat cadre Helios ».\n\n"
              "Ouvrir le document : https://app.example.com/documents/123")
    return render("Aperçu", sample, b, inline_src=src)
