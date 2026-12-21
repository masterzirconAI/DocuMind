"""Invoicing: the Pilot issues numbered invoices to tenants from their billing lines; PDFs are rendered on demand.

- Numbers are sequential per year across the platform (DM-2026-0001…), allocated under an advisory lock.
- Seller (platform) and buyer (tenant billing profile) details are copied into the invoice: an issued invoice never changes.
- An invoice is never deleted: it can be marked paid or cancelled (cancelled lines become billable again).
"""

from __future__ import annotations

import io
import uuid
from datetime import date, timedelta
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.errors import ValidationFailed
from app.models import BillingEntry, Invoice, SystemSetting, Tenant, TenantSetting

SELLER_KEY, BUYER_KEY = "billing.seller", "billing.profile"
SELLER_DEFAULT = {"name": "", "address": "", "vat_number": "", "registration": "", "email": "", "iban": "",
                  "vat_rate": 20.0, "payment_days": 30, "prefix": "DM", "legal_mentions": ""}
BUYER_DEFAULT = {"name": "", "address": "", "vat_number": "", "email": ""}


def seller(db: Session) -> dict[str, Any]:
    v = db.scalar(select(SystemSetting.value).where(SystemSetting.key == SELLER_KEY)) or {}
    return {**SELLER_DEFAULT, **v}


def set_seller(db: Session, values: dict[str, Any]) -> dict[str, Any]:
    row = db.scalar(select(SystemSetting).where(SystemSetting.key == SELLER_KEY))
    merged = {**SELLER_DEFAULT, **values}
    if row is None:
        db.add(SystemSetting(key=SELLER_KEY, value=merged, description="Platform seller details printed on invoices"))
    else:
        row.value = merged
    db.flush()
    return merged


def buyer(db: Session, tenant_id: uuid.UUID) -> dict[str, Any]:
    v = db.scalar(select(TenantSetting.value).where(TenantSetting.tenant_id == tenant_id, TenantSetting.key == BUYER_KEY)) or {}
    out = {**BUYER_DEFAULT, **v}
    if not out["name"]:
        t = db.get(Tenant, tenant_id)
        out["name"] = t.name if t else ""
    return out


def set_buyer(db: Session, tenant_id: uuid.UUID, values: dict[str, Any]) -> dict[str, Any]:
    row = db.scalar(select(TenantSetting).where(TenantSetting.tenant_id == tenant_id, TenantSetting.key == BUYER_KEY))
    merged = {**BUYER_DEFAULT, **values}
    if row is None:
        db.add(TenantSetting(tenant_id=tenant_id, key=BUYER_KEY, value=merged))
    else:
        row.value = merged
    db.flush()
    return buyer(db, tenant_id)


def uninvoiced(db: Session, tenant_id: uuid.UUID) -> list[BillingEntry]:
    return list(db.scalars(select(BillingEntry).where(BillingEntry.tenant_id == tenant_id, BillingEntry.invoice_id.is_(None))
                           .order_by(BillingEntry.created_at)))


def _next_number(db: Session, prefix: str, year: int) -> str:
    db.execute(text("SELECT pg_advisory_xact_lock(hashtext('invoice-number'))"))
    pattern = f"{prefix}-{year}-%"
    last = db.scalar(select(Invoice.number).where(Invoice.number.like(pattern)).order_by(Invoice.number.desc()).limit(1))
    seq = int(last.rsplit("-", 1)[1]) + 1 if last else 1
    return f"{prefix}-{year}-{seq:04d}"


def issue(db: Session, tenant_id: uuid.UUID, entry_ids: list[uuid.UUID] | None = None) -> Invoice:
    s = seller(db)
    if not s["name"] or not s["address"]:
        raise ValidationFailed("Fill in the seller details (name and address) before issuing invoices", code="seller_missing")
    entries = uninvoiced(db, tenant_id)
    if entry_ids:
        wanted = {str(i) for i in entry_ids}
        entries = [e for e in entries if str(e.id) in wanted]
    if not entries:
        raise ValidationFailed("No billing line left to invoice for this organisation", code="nothing_to_invoice")
    currencies = {e.currency for e in entries}
    if len(currencies) > 1:
        raise ValidationFailed("Lines in different currencies must be invoiced separately", code="mixed_currency")
    today = date.today()
    subtotal = sum(e.amount_cents for e in entries)
    rate = float(s.get("vat_rate") or 0)
    vat = round(subtotal * rate / 100)
    inv = Invoice(tenant_id=tenant_id, number=_next_number(db, str(s.get("prefix") or "DM"), today.year), issued_on=today,
                  due_on=today + timedelta(days=int(s.get("payment_days") or 30)), status="issued", currency=currencies.pop(),
                  subtotal_cents=subtotal, vat_rate=rate, vat_cents=vat, total_cents=subtotal + vat,
                  lines=[{"description": e.description, "module": e.module, "quantity": e.quantity,
                          "unit_price_cents": e.unit_price_cents, "amount_cents": e.amount_cents,
                          "period": f"{e.period_start:%d/%m/%Y} → {e.period_end:%d/%m/%Y}"} for e in entries],
                  seller=s, buyer=buyer(db, tenant_id))
    db.add(inv)
    db.flush()
    for e in entries:
        e.invoice_id = inv.id
    db.flush()
    return inv


def set_status(db: Session, inv: Invoice, status: str) -> Invoice:
    if inv.status == "cancelled":
        raise ValidationFailed("This invoice is cancelled", code="invoice_cancelled")
    if status == "paid":
        inv.status, inv.paid_on = "paid", date.today()
    elif status == "cancelled":
        inv.status = "cancelled"
        for e in db.scalars(select(BillingEntry).where(BillingEntry.invoice_id == inv.id)):
            e.invoice_id = None  # lines can be invoiced again (credit note logic kept simple)
    else:
        raise ValidationFailed("Unknown status")
    db.flush()
    return inv


def out(inv: Invoice, tenant_name: str | None = None) -> dict[str, Any]:
    return {"id": str(inv.id), "number": inv.number, "tenant_id": str(inv.tenant_id), "tenant": tenant_name or inv.buyer.get("name"),
            "issued_on": inv.issued_on, "due_on": inv.due_on, "status": inv.status, "currency": inv.currency,
            "subtotal_cents": inv.subtotal_cents, "vat_rate": inv.vat_rate, "vat_cents": inv.vat_cents,
            "total_cents": inv.total_cents, "paid_on": inv.paid_on, "lines": inv.lines,
            "overdue": inv.status == "issued" and inv.due_on < date.today()}


def _money(cents: int, currency: str) -> str:
    v = f"{cents / 100:,.2f}".replace(",", " ").replace(".", ",")
    return f"{v} {'€' if currency == 'EUR' else currency}"


def render_pdf(inv: Invoice) -> bytes:
    """A4 invoice with seller/buyer blocks, lines, totals and legal mentions."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm, bottomMargin=16 * mm,
                            title=f"Facture {inv.number}", author=inv.seller.get("name") or "Doctasens AI")
    ss = getSampleStyleSheet()
    small = ParagraphStyle("small", parent=ss["Normal"], fontSize=8.5, leading=11)
    normal = ParagraphStyle("n", parent=ss["Normal"], fontSize=9.5, leading=13)
    esc = lambda t: (str(t or "")).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\n", "<br/>")  # noqa: E731
    s, b = inv.seller, inv.buyer
    story: list[Any] = []
    head = Table([[Paragraph(f"<b>{esc(s.get('name'))}</b><br/>{esc(s.get('address'))}"
                             + (f"<br/>TVA : {esc(s['vat_number'])}" if s.get("vat_number") else "")
                             + (f"<br/>{esc(s['registration'])}" if s.get("registration") else "")
                             + (f"<br/>{esc(s['email'])}" if s.get("email") else ""), normal),
                   Paragraph(f"<para alignment='right'><font size=18 color='#1e3a8a'><b>FACTURE</b></font><br/>"
                             f"N° <b>{esc(inv.number)}</b><br/>Date : {inv.issued_on.strftime('%d/%m/%Y')}<br/>"
                             f"Échéance : {inv.due_on.strftime('%d/%m/%Y')}</para>", normal)]],
                 colWidths=[100 * mm, 74 * mm])
    head.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP")]))
    story += [head, Spacer(1, 10 * mm)]
    story.append(Table([[Paragraph("<b>Facturé à</b><br/>" + esc(b.get("name")) + (f"<br/>{esc(b['address'])}" if b.get("address") else "")
                                   + (f"<br/>TVA : {esc(b['vat_number'])}" if b.get("vat_number") else ""), normal)]],
                       colWidths=[90 * mm], style=TableStyle([("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
                                                             ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f8fafc")),
                                                             ("LEFTPADDING", (0, 0), (-1, -1), 8), ("TOPPADDING", (0, 0), (-1, -1), 6),
                                                             ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]), hAlign="RIGHT"))
    story.append(Spacer(1, 8 * mm))
    rows = [["Désignation", "Période", "Qté", "Prix unitaire HT", "Montant HT"]]
    for line in inv.lines:
        rows.append([Paragraph(esc(line["description"]), small), Paragraph(esc(line.get("period", "")), small), str(line["quantity"]),
                     _money(line["unit_price_cents"], inv.currency), _money(line["amount_cents"], inv.currency)])
    t = Table(rows, colWidths=[62 * mm, 42 * mm, 14 * mm, 28 * mm, 28 * mm], repeatRows=1)
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e3a8a")), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                           ("FONTSIZE", (0, 0), (-1, -1), 8.5), ("ALIGN", (2, 0), (-1, -1), "RIGHT"), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                           ("LINEBELOW", (0, 1), (-1, -1), 0.25, colors.HexColor("#e2e8f0")),
                           ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
    story += [t, Spacer(1, 6 * mm)]
    totals = Table([["Total HT", _money(inv.subtotal_cents, inv.currency)],
                    [f"TVA {inv.vat_rate:g} %", _money(inv.vat_cents, inv.currency)],
                    ["Total TTC", _money(inv.total_cents, inv.currency)]], colWidths=[40 * mm, 34 * mm], hAlign="RIGHT")
    totals.setStyle(TableStyle([("ALIGN", (1, 0), (1, -1), "RIGHT"), ("FONTSIZE", (0, 0), (-1, -1), 9.5),
                                ("FONTNAME", (0, 2), (-1, 2), "Helvetica-Bold"), ("LINEABOVE", (0, 2), (-1, 2), 0.75, colors.HexColor("#1e3a8a"))]))
    story += [totals, Spacer(1, 10 * mm)]
    pay = f"Paiement à {int(s.get('payment_days') or 30)} jours, avant le {inv.due_on.strftime('%d/%m/%Y')}."
    if s.get("iban"):
        pay += f" Virement : IBAN {esc(s['iban'])}."
    story.append(Paragraph(pay, small))
    if s.get("legal_mentions"):
        story += [Spacer(1, 3 * mm), Paragraph(esc(s["legal_mentions"]), small)]
    if inv.status == "cancelled":
        story += [Spacer(1, 6 * mm), Paragraph("<font color='#b91c1c'><b>FACTURE ANNULÉE</b></font>", normal)]
    elif inv.status == "paid" and inv.paid_on:
        story += [Spacer(1, 6 * mm), Paragraph(f"<font color='#15803d'><b>Acquittée le {inv.paid_on.strftime('%d/%m/%Y')}</b></font>", normal)]
    doc.build(story)
    return buf.getvalue()

