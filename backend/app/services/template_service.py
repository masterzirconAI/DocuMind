"""Document templates per type: a layout (colours, font, header, footer) suggested from the organisation's logo,
or a letterhead the administrator uploads (PDF or image, used as the page background). Documents written with
Victor are rendered to PDF with the template of their type."""
from __future__ import annotations

import base64
import html
import io
import re
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ValidationFailed
from app.models import DocumentType, Tenant, TenantSetting

KEY = "templates.by_type"
FONTS = {"Helvetica": ("Helvetica", "Helvetica-Bold"), "Times": ("Times-Roman", "Times-Bold"), "Courier": ("Courier", "Courier-Bold")}
MAX_LETTERHEAD = 3 * 1024 * 1024


def _all(db: Session, tenant_id: uuid.UUID) -> dict[str, Any]:
    v = db.scalar(select(TenantSetting.value).where(TenantSetting.tenant_id == tenant_id, TenantSetting.key == KEY))
    return dict(v) if isinstance(v, dict) else {}


def _store(db: Session, tenant_id: uuid.UUID, value: dict[str, Any]) -> None:
    row = db.scalar(select(TenantSetting).where(TenantSetting.tenant_id == tenant_id, TenantSetting.key == KEY))
    if row is None:
        db.add(TenantSetting(tenant_id=tenant_id, key=KEY, value=value))
    else:
        row.value = value
    db.flush()


def _type(db: Session, tenant_id: uuid.UUID, type_id: uuid.UUID) -> DocumentType:
    t = db.get(DocumentType, type_id)
    if t is None or t.tenant_id != tenant_id:
        raise ValidationFailed("Type documentaire inconnu")
    return t


def _hex(rgb: tuple[int, int, int]) -> str:
    return "#{:02x}{:02x}{:02x}".format(*rgb)


def logo_palette(png: bytes | None) -> list[str]:
    """Dominant colours of the logo, white, black and greys left out."""
    if not png:
        return []
    from PIL import Image

    img = Image.open(io.BytesIO(png)).convert("RGBA")
    img.thumbnail((120, 120))
    bg = Image.new("RGBA", img.size, (255, 255, 255, 255))
    bg.alpha_composite(img)
    q = bg.convert("RGB").quantize(colors=8)
    pal = q.getpalette() or []
    counts = sorted(q.getcolors() or [], reverse=True)
    out = []
    for _n, idx in counts:
        r, g, b = pal[idx * 3: idx * 3 + 3]
        if max(r, g, b) - min(r, g, b) < 28:  # grey, white or black
            continue
        out.append(_hex((r, g, b)))
    return out[:3]


def suggest(db: Session, tenant_id: uuid.UUID, type_id: uuid.UUID) -> dict[str, Any]:
    from app.services.email_branding import load

    dtype = _type(db, tenant_id, type_id)
    b = load(db, tenant_id)
    colours = logo_palette(b.logo_png)
    formal = any(k in (dtype.code + " " + dtype.name).lower() for k in ("contrat", "contract", "juridique", "legal", "acte", "courrier", "letter"))
    return {"source": "suggested", "name": f"Modèle {dtype.name}", "primary": colours[0] if colours else "#1e3a8a",
            "accent": colours[1] if len(colours) > 1 else "#64748b", "font": "Times" if formal else "Helvetica",
            "header": "logo_left", "show_logo": b.logo_png is not None, "show_metadata": True,
            "footer": f"{b.tenant_name or ''} — document généré par Doctasens AI".strip(" —"), "letterhead": None,
            "palette_from_logo": colours}


def get(db: Session, tenant_id: uuid.UUID, type_id: uuid.UUID) -> dict[str, Any] | None:
    t = _all(db, tenant_id).get(str(type_id))
    if not t:
        return None
    return {k: v for k, v in t.items() if k != "letterhead_b64"} | {"has_letterhead": bool(t.get("letterhead_b64"))}


def listing(db: Session, tenant_id: uuid.UUID) -> dict[str, Any]:
    return {k: get(db, tenant_id, uuid.UUID(k)) for k in _all(db, tenant_id)}


def save(db: Session, tenant_id: uuid.UUID, type_id: uuid.UUID, tpl: dict[str, Any] | None) -> dict[str, Any] | None:
    _type(db, tenant_id, type_id)
    cur = _all(db, tenant_id)
    if tpl is None:
        cur.pop(str(type_id), None)
        _store(db, tenant_id, cur)
        return None
    for c in ("primary", "accent"):
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", str(tpl.get(c) or "")):
            raise ValidationFailed("Couleur invalide (format #RRGGBB)")
    prev = cur.get(str(type_id)) or {}
    cur[str(type_id)] = {"source": tpl.get("source") if tpl.get("source") in ("suggested", "uploaded", "custom") else "custom",
                         "name": str(tpl.get("name") or "Modèle")[:80], "primary": tpl["primary"], "accent": tpl["accent"],
                         "font": tpl.get("font") if tpl.get("font") in FONTS else "Helvetica",
                         "header": tpl.get("header") if tpl.get("header") in ("logo_left", "logo_center", "logo_right", "none") else "logo_left",
                         "show_logo": bool(tpl.get("show_logo", True)), "show_metadata": bool(tpl.get("show_metadata", True)),
                         "footer": str(tpl.get("footer") or "")[:200], **({k: prev[k] for k in ("letterhead_b64", "letterhead_mime") if k in prev})}
    _store(db, tenant_id, cur)
    return get(db, tenant_id, type_id)


def upload_letterhead(db: Session, tenant_id: uuid.UUID, type_id: uuid.UUID, data: bytes, filename: str) -> dict[str, Any] | None:
    if len(data) > MAX_LETTERHEAD:
        raise ValidationFailed("Le papier à en-tête doit faire 3 Mo au plus")
    if data[:5] == b"%PDF-":
        mime = "application/pdf"
        from pypdf import PdfReader, PdfWriter

        try:
            reader = PdfReader(io.BytesIO(data))
            w = PdfWriter()
            w.add_page(reader.pages[0])  # only the first page is used
            buf = io.BytesIO()
            w.write(buf)
            data = buf.getvalue()
        except Exception as exc:  # noqa: BLE001
            raise ValidationFailed("PDF illisible") from exc
    else:
        from PIL import Image, UnidentifiedImageError

        try:
            img = Image.open(io.BytesIO(data))
            img.load()
        except (UnidentifiedImageError, OSError) as exc:
            raise ValidationFailed("Utilisez un PDF, un PNG ou un JPEG") from exc
        img = img.convert("RGB")
        img.thumbnail((1654, 2339))
        buf = io.BytesIO()
        img.save(buf, "PNG")
        data, mime = buf.getvalue(), "image/png"
    cur = _all(db, tenant_id)
    base = cur.get(str(type_id)) or suggest(db, tenant_id, type_id)
    base.update({"source": "uploaded", "letterhead_b64": base64.b64encode(data).decode(), "letterhead_mime": mime,
                 "letterhead_name": filename[:120], "header": "none", "show_logo": False})
    base.pop("palette_from_logo", None)
    base.pop("letterhead", None)
    cur[str(type_id)] = base
    _store(db, tenant_id, cur)
    return get(db, tenant_id, type_id)


# ------------------------------------------------------------------ rendering
def _inline(text: str) -> str:
    t = html.escape(text)
    t = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t)
    return re.sub(r"(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)", r"<i>\1</i>", t)


def render(db: Session, tenant_id: uuid.UUID, type_id: uuid.UUID | None, *, title: str, body: str,
           metadata: list[tuple[str, str]] | None = None) -> bytes:
    """Render a PDF: header (logo), title, optional metadata block, body (light Markdown), footer with page numbers."""
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.lib.utils import ImageReader
    from reportlab.platypus import ListFlowable, ListItem, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    from app.services.email_branding import load

    raw = _all(db, tenant_id).get(str(type_id)) if type_id else None
    tpl = raw or (suggest(db, tenant_id, type_id) if type_id else {"primary": "#1e3a8a", "accent": "#64748b", "font": "Helvetica",
                                                                     "header": "logo_left", "show_logo": True, "show_metadata": True, "footer": ""})
    regular, bold = FONTS.get(tpl.get("font") or "Helvetica", FONTS["Helvetica"])
    primary, accent = colors.HexColor(tpl["primary"]), colors.HexColor(tpl["accent"])
    brand = load(db, tenant_id)
    tenant = db.get(Tenant, tenant_id)
    letter = base64.b64decode(raw["letterhead_b64"]) if raw and raw.get("letterhead_b64") else None
    letter_mime = raw.get("letterhead_mime") if raw else None
    top = 38 * mm if (tpl.get("header") != "none" and tpl.get("show_logo") and brand.logo_png) else 22 * mm
    if letter:
        top = 45 * mm

    def page(c: Any, d: Any) -> None:
        c.saveState()
        W, H = A4
        if letter and letter_mime == "image/png":
            c.drawImage(ImageReader(io.BytesIO(letter)), 0, 0, W, H)
        if tpl.get("header") != "none" and tpl.get("show_logo") and brand.logo_png:
            img = ImageReader(io.BytesIO(brand.logo_png))
            iw, ih = img.getSize()
            h = 16 * mm
            w = iw * h / ih
            x = {"logo_left": 18 * mm, "logo_center": (W - w) / 2, "logo_right": W - 18 * mm - w}.get(tpl.get("header"), 18 * mm)
            c.drawImage(img, x, H - 12 * mm - h, w, h, mask="auto")
        if not letter:
            c.setStrokeColor(primary)
            c.setLineWidth(1.4)
            c.line(18 * mm, H - top + 6 * mm, W - 18 * mm, H - top + 6 * mm)
        c.setFont(regular, 8)
        c.setFillColor(accent)
        c.drawString(18 * mm, 10 * mm, (tpl.get("footer") or (tenant.name if tenant else ""))[:140])
        c.drawRightString(W - 18 * mm, 10 * mm, f"{d.page}")
        c.restoreState()

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm, topMargin=top, bottomMargin=20 * mm,
                            title=title, author=tenant.name if tenant else "", creator="Doctasens AI")
    st = {"t": ParagraphStyle("t", fontName=bold, fontSize=18, leading=22, textColor=primary, spaceAfter=10, alignment=TA_LEFT),
          "h1": ParagraphStyle("h1", fontName=bold, fontSize=13.5, leading=17, textColor=primary, spaceBefore=10, spaceAfter=4),
          "h2": ParagraphStyle("h2", fontName=bold, fontSize=11.5, leading=15, textColor=colors.HexColor("#111827"), spaceBefore=8, spaceAfter=3),
          "p": ParagraphStyle("p", fontName=regular, fontSize=10.5, leading=15, spaceAfter=6),
          "m": ParagraphStyle("m", fontName=regular, fontSize=9, leading=12, textColor=colors.HexColor("#374151")),
          "c": ParagraphStyle("c", fontName=regular, fontSize=10.5, leading=15, alignment=TA_CENTER),
          "r": ParagraphStyle("r", fontName=regular, fontSize=10.5, leading=15, alignment=TA_RIGHT)}
    story: list[Any] = [Paragraph(_inline(title), st["t"])]
    if tpl.get("show_metadata") and metadata:
        rows = [[Paragraph(f"<b>{html.escape(k)}</b>", st["m"]), Paragraph(html.escape(v), st["m"])] for k, v in metadata if v]
        if rows:
            t = Table(rows, colWidths=[50 * mm, None])
            t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f8fafc")), ("LINEBEFORE", (0, 0), (0, -1), 2, primary),
                                   ("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]))
            story += [t, Spacer(1, 8)]
    bullets: list[Any] = []

    def flush() -> None:
        if bullets:
            story.append(ListFlowable([ListItem(b, leftIndent=10) for b in bullets], bulletType="bullet", start="•", leftIndent=12))
            bullets.clear()
    para: list[str] = []

    def flush_para() -> None:
        if para:
            story.append(Paragraph(_inline(" ".join(para)), st["p"]))
            para.clear()
    for line in (body or "").splitlines():
        s = line.rstrip()
        if not s.strip():
            flush_para()
            flush()
            continue
        if s.startswith("## "):
            flush_para()
            flush()
            story.append(Paragraph(_inline(s[3:]), st["h2"]))
        elif s.startswith("# "):
            flush_para()
            flush()
            story.append(Paragraph(_inline(s[2:]), st["h1"]))
        elif re.match(r"^\s*[-*•] ", s):
            flush_para()
            bullets.append(Paragraph(_inline(re.sub(r"^\s*[-*•] ", "", s)), st["p"]))
        else:
            flush()
            para.append(s.strip())
    flush_para()
    flush()
    doc.build(story, onFirstPage=page, onLaterPages=page)
    pdf = buf.getvalue()
    if letter and letter_mime == "application/pdf":  # merge each page onto the letterhead
        from pypdf import PdfReader, PdfWriter

        bg = PdfReader(io.BytesIO(letter)).pages[0]
        w = PdfWriter()
        for p in PdfReader(io.BytesIO(pdf)).pages:
            base = w.add_blank_page(width=p.mediabox.width, height=p.mediabox.height)
            base.merge_page(bg)
            base.merge_page(p)
        out = io.BytesIO()
        w.write(out)
        pdf = out.getvalue()
    return pdf
