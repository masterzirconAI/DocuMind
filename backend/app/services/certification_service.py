"""Issue and verify system document certificates.

Private signing keys remain in Azure Key Vault. The original source PDF is never
modified; the stamped copy is stored as a separate object.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import secrets
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import Conflict, ValidationFailed
from app.models import Document, DocumentCertification, DocumentMetadataValue, DocumentVersion, MetadataDefinition
from app.storage.providers import get_storage


def _canonical(value: dict) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _key_vault_client():
    settings = get_settings()
    if not settings.certification_key_vault_url or not settings.certification_key_name:
        raise ValidationFailed("Document certification is not configured: Azure Key Vault key is missing",
                               code="certification_not_configured")
    try:
        from azure.identity import DefaultAzureCredential
        from azure.keyvault.keys import KeyClient
        from azure.keyvault.keys.crypto import CryptographyClient
    except ImportError as exc:
        raise ValidationFailed("Install azure-identity and azure-keyvault-keys to enable certification",
                               code="certification_dependencies_missing") from exc
    credential = DefaultAzureCredential()
    client = KeyClient(vault_url=settings.certification_key_vault_url, credential=credential)
    key = client.get_key(settings.certification_key_name, version=settings.certification_key_version)
    crypto = CryptographyClient(key, credential=credential)
    return crypto, key.id


def _metadata_payload(db: Session, doc: Document) -> dict:
    values = dict(db.execute(
        select(MetadataDefinition.technical_name, DocumentMetadataValue.value)
        .join(MetadataDefinition, MetadataDefinition.id == DocumentMetadataValue.definition_id)
        .where(DocumentMetadataValue.document_id == doc.id)
    ).all())
    return {"title": doc.title, "document_type_id": str(doc.document_type_id) if doc.document_type_id else None,
            "document_type_name": doc.document_type.name if doc.document_type else None, "values": values}


def _sign(payload: bytes) -> tuple[str, str, str]:
    from azure.keyvault.keys.crypto import SignatureAlgorithm

    crypto, key_id = _key_vault_client()
    digest = hashlib.sha256(payload).digest()
    result = crypto.sign(SignatureAlgorithm.es256, digest)
    return base64.b64encode(result.signature).decode("ascii"), key_id, "ES256"


def _verify(payload: bytes, signature: str, key_id: str, algorithm: str) -> bool:
    from azure.identity import DefaultAzureCredential
    from azure.keyvault.keys import KeyClient
    from azure.keyvault.keys.crypto import CryptographyClient, SignatureAlgorithm

    settings = get_settings()
    if algorithm != "ES256" or not settings.certification_key_vault_url or not settings.certification_key_name:
        return False
    credential = DefaultAzureCredential()
    key = KeyClient(vault_url=settings.certification_key_vault_url, credential=credential).get_key(
        settings.certification_key_name, version=key_id.rsplit("/", 1)[-1] if "/" in key_id else None
    )
    crypto = CryptographyClient(key, credential=credential)
    return bool(crypto.verify(SignatureAlgorithm.es256, hashlib.sha256(payload).digest(),
                              base64.b64decode(signature, validate=True)).is_valid)


def _certified_pdf(source: bytes, verification_url: str) -> bytes:
    try:
        import qrcode
        from pypdf import PdfReader, PdfWriter
        from reportlab.lib.units import mm
        from reportlab.lib.utils import ImageReader
        from reportlab.pdfgen import canvas
    except ImportError as exc:
        raise ValidationFailed("PDF certification dependencies are missing", code="certification_dependencies_missing") from exc
    qr = qrcode.QRCode(version=None, error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=8, border=2)
    qr.add_data(verification_url)
    qr.make(fit=True)
    image = qr.make_image(fill_color="black", back_color="white").convert("RGB")
    qr_stream = io.BytesIO()
    image.save(qr_stream, format="PNG")
    qr_stream.seek(0)

    reader = PdfReader(io.BytesIO(source))
    if not reader.pages:
        raise ValidationFailed("The PDF contains no page", code="invalid_pdf")
    page = reader.pages[-1]
    width, height = float(page.mediabox.width), float(page.mediabox.height)
    overlay_stream = io.BytesIO()
    layer = canvas.Canvas(overlay_stream, pagesize=(width, height))
    size, margin = 22 * mm, 10 * mm
    layer.drawImage(ImageReader(qr_stream), width - margin - size, margin, width=size, height=size,
                    preserveAspectRatio=True, mask="auto")
    layer.setFont("Helvetica", 5)
    layer.drawRightString(width - margin, margin - 2, "Doctasens AI certified")
    layer.save()
    overlay_stream.seek(0)
    overlay = PdfReader(overlay_stream).pages[0]
    page.merge_page(overlay)
    writer = PdfWriter()
    for item in reader.pages:
        writer.add_page(item)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def certify_document(db: Session, doc: Document) -> DocumentCertification:
    if doc.mime_type != "application/pdf":
        raise ValidationFailed("Only PDF documents can currently be certified", code="unsupported_certification_format")
    existing = db.scalar(select(DocumentCertification).where(
        DocumentCertification.document_id == doc.id,
        DocumentCertification.version_number == doc.current_version,
        DocumentCertification.status == "authentic",
        DocumentCertification.revoked_at.is_(None),
    ))
    if existing:
        return existing

    version = db.scalar(select(DocumentVersion).where(
        DocumentVersion.document_id == doc.id, DocumentVersion.version_number == doc.current_version))
    if version is None:
        raise Conflict("Current document version was not found", code="document_version_missing")
    with get_storage(doc.storage_provider).open(version.storage_path) as source_file:
        original = source_file.read()
    document_hash = hashlib.sha256(original).hexdigest()
    if document_hash != version.sha256:
        raise Conflict("Stored source does not match the recorded version hash", code="source_hash_mismatch")

    issued_at = datetime.now(UTC)
    verification_id = secrets.token_urlsafe(32)
    metadata_hash = hashlib.sha256(_canonical(_metadata_payload(db, doc))).hexdigest()
    visible = {"title": doc.title, "document_type": doc.document_type.name if doc.document_type else None,
               "version": doc.current_version, "issued_at": issued_at.isoformat()}
    signed = _canonical({"verification_id": verification_id, "tenant_id": str(doc.tenant_id),
                         "document_id": str(doc.id), "version": doc.current_version,
                         "document_sha256": document_hash, "metadata_sha256": metadata_hash,
                         "issued_at": issued_at.isoformat()})
    signature, key_reference, algorithm = _sign(signed)

    settings = get_settings()
    base_url = settings.certification_public_base_url or settings.public_app_url
    if not base_url.startswith("https://"):
        raise ValidationFailed("Certification public URL must use HTTPS", code="certification_https_required")
    verification_url = f"{base_url.rstrip('/')}/verify/{verification_id}"
    certified = _certified_pdf(original, verification_url)
    certified_hash = hashlib.sha256(certified).hexdigest()
    output_path = f"certifications/{doc.tenant_id}/{doc.id}/v{doc.current_version}/{verification_id}.pdf"
    storage = get_storage(doc.storage_provider)
    storage.put(output_path, io.BytesIO(certified), content_type="application/pdf")

    row = DocumentCertification(
        tenant_id=doc.tenant_id, document_id=doc.id, version_number=doc.current_version,
        verification_id=verification_id, document_sha256=document_hash, metadata_sha256=metadata_hash,
        signature_algorithm=algorithm, key_reference=key_reference, signature=signature,
        certified_storage_path=output_path, certified_sha256=certified_hash,
        status="authentic", visible_metadata=visible, issued_at=issued_at,
    )
    db.add(row)
    db.flush()
    return row


class _storage_context:
    def __init__(self, provider: str) -> None:
        self.provider = provider

    def __enter__(self):
        return get_storage(self.provider)

    def __exit__(self, *_):
        return False


def verify_certificate(db: Session, verification_id: str) -> dict:
    row = db.scalar(select(DocumentCertification).where(DocumentCertification.verification_id == verification_id))
    if row is None:
        return {"status": "not_found", "authentic": False}
    if row.revoked_at is not None or row.status == "revoked":
        return {"status": "revoked", "authentic": False, "issued_at": row.issued_at.isoformat()}
    doc = db.scalar(select(Document).where(Document.id == row.document_id, Document.tenant_id == row.tenant_id))
    if doc is None:
        return {"status": "not_found", "authentic": False}
    if doc.current_version != row.version_number:
        return {"status": "obsolete_version", "authentic": False, "issued_at": row.issued_at.isoformat()}
    version = db.scalar(select(DocumentVersion).where(
        DocumentVersion.document_id == row.document_id, DocumentVersion.version_number == row.version_number))
    if version is None:
        return {"status": "not_found", "authentic": False}
    with get_storage(doc.storage_provider).open(version.storage_path) as source:
        current_hash = hashlib.sha256(source.read()).hexdigest()
    if current_hash != row.document_sha256 or current_hash != version.sha256:
        return {"status": "document_modified", "authentic": False}
    current_metadata_hash = hashlib.sha256(_canonical(_metadata_payload(db, doc))).hexdigest()
    if current_metadata_hash != row.metadata_sha256:
        return {"status": "metadata_modified", "authentic": False}
    if row.certified_storage_path and row.certified_sha256:
        with get_storage(doc.storage_provider).open(row.certified_storage_path) as certified_file:
            if hashlib.sha256(certified_file.read()).hexdigest() != row.certified_sha256:
                return {"status": "certified_pdf_modified", "authentic": False}
    payload = _canonical({"verification_id": row.verification_id, "tenant_id": str(row.tenant_id),
                          "document_id": str(row.document_id), "version": row.version_number,
                          "document_sha256": row.document_sha256, "metadata_sha256": row.metadata_sha256,
                          "issued_at": row.issued_at.isoformat()})
    try:
        from azure.core.exceptions import AzureError
        from azure.identity import CredentialUnavailableError

        valid = _verify(payload, row.signature, row.key_reference, row.signature_algorithm)
    except (AzureError, CredentialUnavailableError, ValueError):
        return {"status": "verification_unavailable", "authentic": False}
    return {"status": "authentic" if valid else "invalid_signature", "authentic": valid,
            "issued_at": row.issued_at.isoformat(), "metadata": row.visible_metadata if valid else {}}
