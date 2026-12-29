"""Concatenate documents: the current document followed (or preceded) by other documents or by an uploaded file.

Every part is turned into PDF first — PDF as is, images (JPEG, PNG, TIFF, multi-page included) page by page,
Word / Excel / PowerPoint / OpenDocument / RTF through LibreOffice — then the pages are appended in order. The result
becomes a new version of the current document (nothing is lost: earlier versions stay in its history), the sources are
left untouched and linked to it ("merged_from"), and the pipeline re-reads the merged file (OCR, index).
"""
from __future__ import annotations

import io
import tempfile
import uuid
from pathlib import Path
from typing import BinaryIO

from pypdf import PdfReader, PdfWriter
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import Conflict, ValidationFailed
from app.models import Document
from app.repositories.base import get_owned
from app.storage.providers import get_storage

MAX_PARTS = 20
MAX_PAGES = 2000


def _bytes_of(db: Session, tenant_id: uuid.UUID, doc: Document) -> bytes:
    from app.services import document_service

    v = document_service.get_version(db, tenant_id, doc.id, doc.current_version)
    return b"".join(get_storage(doc.storage_provider).iter_chunks(v.storage_path))


def to_pdf(data: bytes, mime: str, name: str = "part") -> bytes:
    if mime == "application/pdf":
        return data
    if mime.startswith("image/"):
        from PIL import Image, ImageSequence

        img = Image.open(io.BytesIO(data))
        frames = [f.convert("RGB") for f in ImageSequence.Iterator(img)]
        out = io.BytesIO()
        frames[0].save(out, "PDF", save_all=True, append_images=frames[1:], resolution=150)
        return out.getvalue()
    from app.services import preview_service

    if mime in preview_service.OFFICE:
        if not preview_service.soffice_path():
            raise ValidationFailed("Concaténer un fichier Office demande LibreOffice sur le serveur", code="libreoffice_missing")
        with tempfile.TemporaryDirectory(prefix="merge-") as tmp:
            src = Path(tmp) / f"{uuid.uuid4().hex}{preview_service.OFFICE[mime]}"
            src.write_bytes(data)
            out = Path(tmp) / "out"
            out.mkdir()
            preview_service._office_pdf(src, out)  # noqa: SLF001 — same converter as the viewer
            return (out / "document.pdf").read_bytes()
    if mime.startswith("text/"):
        return _text_pdf(data.decode("utf-8", "replace"))
    raise ValidationFailed(f"« {name} » ne peut pas être concaténé (format {mime})", code="unsupported_merge_type")


def _text_pdf(text: str) -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    out = io.BytesIO()
    c = canvas.Canvas(out, pagesize=A4)
    y = A4[1] - 50
    for line in text.splitlines() or [""]:
        for chunk in [line[i:i + 100] for i in range(0, max(len(line), 1), 100)]:
            if y < 50:
                c.showPage()
                y = A4[1] - 50
            c.drawString(50, y, chunk)
            y -= 14
    c.save()
    return out.getvalue()


def merge(parts: list[bytes]) -> bytes:
    writer = PdfWriter()
    pages = 0
    for p in parts:
        reader = PdfReader(io.BytesIO(p))
        if reader.is_encrypted:
            raise ValidationFailed("Un des documents est protégé par mot de passe", code="encrypted_pdf")
        for page in reader.pages:
            writer.add_page(page)
            pages += 1
            if pages > MAX_PAGES:
                raise ValidationFailed(f"Le document concaténé dépasserait {MAX_PAGES} pages", code="too_many_pages")
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def concatenate(db: Session, *, tenant_id: uuid.UUID, user_id: uuid.UUID, document_id: uuid.UUID,
                other_ids: list[uuid.UUID], upload: tuple[BinaryIO, str] | None, position: str = "end",
                comment: str | None = None, access=None) -> Document:  # noqa: ANN001
    from app.services import document_service
    from app.utils.files import inspect_upload

    doc = get_owned(db, Document, tenant_id, document_id, label="Document")
    if doc.checked_out_by and doc.checked_out_by != user_id:
        raise Conflict("Document extrait par un autre utilisateur", code="checked_out")
    if doc.legal_hold:
        raise Conflict("Document sous blocage juridique : il ne peut pas être modifié", code="legal_hold")
    ids = [i for i in dict.fromkeys(other_ids) if i != doc.id]
    if not ids and upload is None:
        raise ValidationFailed("Choisissez au moins un document à concaténer ou importez un fichier", code="nothing_to_merge")
    if len(ids) + (1 if upload else 0) > MAX_PARTS:
        raise ValidationFailed(f"{MAX_PARTS} documents au plus en une fois", code="too_many_parts")
    sources: list[Document] = []
    for i in ids:
        q = select(Document).where(Document.tenant_id == tenant_id, Document.id == i, Document.deleted_at.is_(None))
        if access is not None:
            q = q.where(access)
        src = db.scalar(q)
        if src is None:
            raise ValidationFailed("Un des documents choisis n'existe pas ou ne vous est pas accessible", code="source_not_found")
        sources.append(src)
    others: list[bytes] = [to_pdf(_bytes_of(db, tenant_id, s), s.mime_type, s.title) for s in sources]
    if upload is not None:
        stream, filename = upload
        inspected = inspect_upload(stream, filename)  # same checks as any upload: signature, macros, size
        try:
            others.append(to_pdf(Path(inspected.path).read_bytes(), inspected.mime_type, inspected.safe_name))
        finally:
            Path(inspected.path).unlink(missing_ok=True)
    current = to_pdf(_bytes_of(db, tenant_id, doc), doc.mime_type, doc.title)
    merged = merge([*others, current] if position == "start" else [current, *others])
    base = doc.file_name.rsplit(".", 1)[0] if "." in doc.file_name else doc.file_name
    names = ", ".join([s.title for s in sources] + ([upload[1]] if upload else []))
    doc = document_service.add_version(db, tenant_id=tenant_id, user_id=user_id, document_id=doc.id,
                                       stream=io.BytesIO(merged), filename=f"{base}.pdf",
                                       comment=(comment or f"Concaténé avec : {names}")[:1000], change_reason="merge")
    for s in sources:
        document_service.add_relation(db, tenant_id, doc.id, s.id, "merged_from", user_id)
    return doc
