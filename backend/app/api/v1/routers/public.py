"""Public, unauthenticated information for the "About" page: the offers actually configured on the platform."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, File, Request, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.session import get_db, set_session_tenant
from app.models import ModulePrice, SubscriptionPlan
from app.services.license_service import MODULES

router = APIRouter(prefix="/public", tags=["Public"])


@router.get("/offers")
def offers(db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    """Active plans (with their limits and modules) and the module price list set by the Pilot. Prices that have
    not been set are not shown: the page then says "on quotation" rather than inventing a figure."""
    set_session_tenant(db, None, bypass_rls=True)
    plans = db.scalars(select(SubscriptionPlan).where(SubscriptionPlan.is_active).order_by(SubscriptionPlan.max_users)).all()
    prices = db.scalars(select(ModulePrice).where(ModulePrice.is_active)).all()
    s = get_settings()
    return {
        "plans": [{"code": p.code, "name": p.name, "description": p.description, "max_users": p.max_users,
                   "max_storage_bytes": p.max_storage_bytes, "monthly_ai_credits": p.monthly_ai_credits,
                   "modules": [{"code": m, "label": MODULES.get(m, {}).get("label", m)} for m in p.modules]}
                  for p in plans if p.code != "demo"],
        "module_prices": [{"module": mp.module, "label": MODULES.get(mp.module, {}).get("label", mp.module),
                           "billing_mode": mp.billing_mode, "unit_price_cents": mp.unit_price_cents, "currency": mp.currency}
                          for mp in prices],
        "demo": {"enabled": s.demo_signup_enabled, "days": s.demo_trial_days},
    }


# ------------------------------------------------------------------ free online OCR (public page /ocr-rapide)
OCR_TRY_MAX_BYTES = 4 * 1024 * 1024  # stays under the Vercel proxy body limit
OCR_TRY_MAX_PAGES = 2


def _visitor_ip(request: Request) -> str:
    for h in ("x-vercel-forwarded-for", "x-real-ip", "x-forwarded-for"):
        v = request.headers.get(h)
        if v:
            return v.split(",")[0].strip()[:64]
    return request.client.host if request.client else "unknown"


@router.post("/ocr-try")
async def ocr_try(request: Request, file: UploadFile = File(...)) -> dict[str, Any]:
    """Free OCR of one small image or PDF (first pages only) for visitors of the public site. Nothing is stored:
    the file is read into a temporary folder, OCR runs, and the folder is deleted. Rate limited per visitor and globally."""
    import asyncio
    import tempfile
    import time
    from pathlib import Path

    from app.core.errors import ValidationFailed
    from app.core.rate_limit import hit
    from app.ocr.engine import extract_text, get_ocr_provider

    hit(f"ocr-try:{_visitor_ip(request)}", limit=8, window_seconds=3600)
    hit("ocr-try:all", limit=300, window_seconds=3600)
    data = await file.read(OCR_TRY_MAX_BYTES + 1)
    if len(data) > OCR_TRY_MAX_BYTES:
        raise ValidationFailed("Fichier trop volumineux pour l'essai gratuit (4 Mo au plus)", code="too_large")
    if data[:5] == b"%PDF-":
        mime, ext = "application/pdf", ".pdf"
    elif data[:3] == b"\xff\xd8\xff":
        mime, ext = "image/jpeg", ".jpg"
    elif data[:8] == b"\x89PNG\r\n\x1a\n":
        mime, ext = "image/png", ".png"
    elif data[:4] in (b"II*\x00", b"MM\x00*"):
        mime, ext = "image/tiff", ".tif"
    else:
        raise ValidationFailed("Formats acceptés : PDF, JPEG, PNG ou TIFF", code="unsupported")
    provider = get_ocr_provider()
    if provider is None:
        raise ValidationFailed("OCR momentanément indisponible", code="ocr_unavailable")

    def run() -> dict[str, Any]:
        with tempfile.TemporaryDirectory(prefix="ocr-try-") as tmp:
            path = Path(tmp) / f"doc{ext}"
            if mime == "application/pdf":  # keep only the first pages
                import io

                from pypdf import PdfReader, PdfWriter

                reader = PdfReader(io.BytesIO(data))
                writer = PdfWriter()
                for page in reader.pages[:OCR_TRY_MAX_PAGES]:
                    writer.add_page(page)
                with path.open("wb") as fh:
                    writer.write(fh)
                total = len(reader.pages)
            else:
                path.write_bytes(data)
                total = 1
            started = time.monotonic()
            result = extract_text(path, mime, provider=provider)
            elapsed = time.monotonic() - started
            text = result.full_text.strip()
            return {"text": text[:8000], "truncated": len(text) > 8000, "pages_read": len(result.pages), "pages_total": total,
                    "ocr_used": result.ocr_used, "seconds": round(elapsed, 2), "characters": len(text),
                    "words": len(text.split())}

    try:
        return await asyncio.wait_for(asyncio.to_thread(run), timeout=60)
    except TimeoutError as exc:
        raise ValidationFailed("Le document est trop long à lire pour l'essai gratuit", code="timeout") from exc
