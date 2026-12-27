"""Core ECM domain: folders, documents, versions, types, metadata, tags, relations."""

from __future__ import annotations

import enum
import uuid
from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Computed,
    Date,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, SoftDelete, TenantScoped, Timestamps, UUIDPk


class DocumentStatus(str, enum.Enum):
    uploaded = "uploaded"
    processing = "processing"
    pending_validation = "pending_validation"
    published = "published"
    rejected = "rejected"
    archived = "archived"
    failed = "failed"


class StepStatus(str, enum.Enum):
    pending = "pending"
    running = "running"
    completed = "completed"
    failed = "failed"
    skipped = "skipped"
    not_configured = "not_configured"


class MetadataDataType(str, enum.Enum):
    text = "text"
    long_text = "long_text"
    integer = "integer"
    decimal = "decimal"
    currency = "currency"
    date = "date"
    datetime = "datetime"
    boolean = "boolean"
    dropdown = "dropdown"
    multi_select = "multi_select"
    reference = "reference"
    calculated = "calculated"


class Folder(UUIDPk, Timestamps, TenantScoped, SoftDelete, Base):
    __tablename__ = "folders"
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id", "service_id"], ["tenant_services.tenant_id", "tenant_services.id"], ondelete="RESTRICT"),
        Index(
            "uq_folders_tenant_parent_name_live",
            "tenant_id",
            text("coalesce(parent_id, '00000000-0000-0000-0000-000000000000'::uuid)"),
            text("lower(name)"),
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    service_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True, index=True)
    parent_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("folders.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(String(1000))
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))


class DocumentType(UUIDPk, Timestamps, TenantScoped, Base):
    __tablename__ = "document_types"
    __table_args__ = (
        UniqueConstraint("tenant_id", "code"),
        ForeignKeyConstraint(["tenant_id", "service_id"], ["tenant_services.tenant_id", "tenant_services.id"], ondelete="RESTRICT"),
    )

    service_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True, index=True)
    code: Mapped[str] = mapped_column(String(60), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(String(1000))
    color: Mapped[str | None] = mapped_column(String(20))
    icon: Mapped[str | None] = mapped_column(String(40))
    schema_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    requires_validation: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    classification_hints: Mapped[str | None] = mapped_column(Text)  # used by the AI classifier
    ocr_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    # Binder (classeur) by primary keyword: {"key_field": "supplier_name", "name_template": "{supplier_name} — {year}"}
    binder_rule: Mapped[dict | None] = mapped_column(JSONB)
    # Auto-generated title, e.g. "Facture {invoice_number} — {supplier_name}" (until the user renames the document)
    title_template: Mapped[str | None] = mapped_column(String(300))
    # Records management: {"years": 10, "months": 0, "from": "created" | "metadata:<technical_name>", "action": "review"|"archive"|"destroy"}
    retention_rule: Mapped[dict | None] = mapped_column(JSONB)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    fields: Mapped[list[MetadataDefinition]] = relationship(
        back_populates="document_type",
        order_by="MetadataDefinition.position",
        cascade="all, delete-orphan",
        lazy="selectin",
    )


class MetadataDefinition(UUIDPk, Timestamps, TenantScoped, Base):
    __tablename__ = "metadata_definitions"
    __table_args__ = (
        UniqueConstraint("document_type_id", "technical_name"),
        UniqueConstraint("object_type_id", "technical_name"),
        # A field belongs either to a document type or to a business-object type, never both.
        CheckConstraint("(document_type_id IS NULL) <> (object_type_id IS NULL)", name="single_owner"),
    )

    document_type_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("document_types.id", ondelete="CASCADE"), nullable=True, index=True
    )
    object_type_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("object_types.id", ondelete="CASCADE"), nullable=True, index=True
    )
    technical_name: Mapped[str] = mapped_column(String(80), nullable=False)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(String(1000))
    data_type: Mapped[MetadataDataType] = mapped_column(
        Enum(MetadataDataType, name="metadata_data_type"), nullable=False
    )
    required: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    default_value: Mapped[object | None] = mapped_column(JSONB)
    validation_rules: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    allowed_values: Mapped[list | None] = mapped_column(JSONB)
    searchable: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    visible: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    ai_extraction_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    extraction_prompt: Mapped[str | None] = mapped_column(Text)
    sensitive: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    requires_human_validation: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    document_type: Mapped[DocumentType | None] = relationship(back_populates="fields")


class Document(UUIDPk, Timestamps, TenantScoped, SoftDelete, Base):
    __tablename__ = "documents"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_documents_tenant_id_id"),
        ForeignKeyConstraint(["tenant_id", "service_id"], ["tenant_services.tenant_id", "tenant_services.id"], ondelete="RESTRICT"),
        Index("ix_documents_tenant_sha256", "tenant_id", "sha256"),
        Index("ix_documents_search", "search_vector", postgresql_using="gin"),
        Index("ix_documents_tenant_folder", "tenant_id", "folder_id"),
        Index("ix_documents_follow_up", "follow_up_at", postgresql_where=text("follow_up_at IS NOT NULL")),
        Index("ix_documents_status_reason_by_fk", "status_reason_by"),
        Index("ix_documents_legal_hold_by_fk", "legal_hold_by"),
        Index("ix_documents_retention", "tenant_id", "retention_until", postgresql_where=text("retention_until IS NOT NULL")),
        Index("ix_documents_tenant_binder", "tenant_id", "binder"),
    )

    service_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True, index=True)
    folder_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("folders.id", ondelete="SET NULL")
    )
    parent_document_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("documents.id", ondelete="SET NULL"), index=True
    )
    document_type_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("document_types.id", ondelete="SET NULL"), index=True
    )
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    file_name: Mapped[str] = mapped_column(String(500), nullable=False)
    original_file_name: Mapped[str] = mapped_column(String(500), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(150), nullable=False)
    extension: Mapped[str] = mapped_column(String(20), nullable=False)
    file_size: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    page_count: Mapped[int | None] = mapped_column(Integer)
    storage_provider: Mapped[str] = mapped_column(String(30), nullable=False)
    storage_path: Mapped[str] = mapped_column(String(1000), nullable=False)
    current_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    owner_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    status: Mapped[DocumentStatus] = mapped_column(
        Enum(DocumentStatus, name="document_status"), nullable=False, default=DocumentStatus.uploaded
    )
    language: Mapped[str | None] = mapped_column(String(10))
    content_text: Mapped[str | None] = mapped_column(Text)
    duplicate_of_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("documents.id", ondelete="SET NULL")
    )

    scan_status: Mapped[StepStatus] = mapped_column(
        Enum(StepStatus, name="step_status"), nullable=False, default=StepStatus.pending
    )
    ocr_status: Mapped[StepStatus] = mapped_column(
        Enum(StepStatus, name="step_status", create_type=False), nullable=False, default=StepStatus.pending
    )
    ai_status: Mapped[StepStatus] = mapped_column(
        Enum(StepStatus, name="step_status", create_type=False), nullable=False, default=StepStatus.pending
    )
    classification_status: Mapped[StepStatus] = mapped_column(
        Enum(StepStatus, name="step_status", create_type=False), nullable=False, default=StepStatus.pending
    )
    validation_status: Mapped[StepStatus] = mapped_column(
        Enum(StepStatus, name="step_status", create_type=False), nullable=False, default=StepStatus.pending
    )
    classification_confidence: Mapped[float | None] = mapped_column(Float)

    checked_out_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    checked_out_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    binder: Mapped[str | None] = mapped_column(String(300))  # computed from the type's binder rule
    title_auto: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    # Rejection / hold: always carries a reason, and a follow-up date so nobody forgets to deal with it.
    on_hold: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    status_reason: Mapped[str | None] = mapped_column(Text)
    status_reason_kind: Mapped[str | None] = mapped_column(String(20))  # rejected | on_hold
    status_reason_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    status_reason_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    follow_up_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    follow_up_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    # Retention & legal hold
    retention_until: Mapped[date | None] = mapped_column(Date)
    retention_status: Mapped[str | None] = mapped_column(String(30))  # due | pending_destruction | archived | extended
    legal_hold: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    legal_hold_reason: Mapped[str | None] = mapped_column(Text)
    legal_hold_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    legal_hold_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    search_vector: Mapped[str | None] = mapped_column(
        TSVECTOR,
        Computed(
            "setweight(to_tsvector('simple', coalesce(title, '')), 'A') || "
            "setweight(to_tsvector('simple', coalesce(original_file_name, '')), 'B') || "
            "setweight(to_tsvector('simple', coalesce(left(content_text, 200000), '')), 'C')",
            persisted=True,
        ),
    )

    document_type: Mapped[DocumentType | None] = relationship(lazy="joined")
    tags: Mapped[list[DocumentTag]] = relationship(cascade="all, delete-orphan", lazy="selectin")


class DocumentVersion(UUIDPk, TenantScoped, Base):
    __tablename__ = "document_versions"
    __table_args__ = (UniqueConstraint("document_id", "version_number"),)

    document_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    author_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    comment: Mapped[str | None] = mapped_column(String(1000))
    change_reason: Mapped[str | None] = mapped_column(String(500))
    file_name: Mapped[str] = mapped_column(String(500), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(150), nullable=False)
    file_size: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    storage_path: Mapped[str] = mapped_column(String(1000), nullable=False)
    # pending | available | failed | deletion_pending — only "available" versions can be downloaded
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="available", server_default="available")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class DocumentMetadataValue(UUIDPk, Timestamps, TenantScoped, Base):
    __tablename__ = "document_metadata_values"
    __table_args__ = (UniqueConstraint("document_id", "definition_id"),)

    document_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    definition_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("metadata_definitions.id", ondelete="CASCADE"), nullable=False
    )
    value: Mapped[object | None] = mapped_column(JSONB)
    source: Mapped[str] = mapped_column(String(20), nullable=False, default="manual")  # manual | ai | connector
    confidence: Mapped[float | None] = mapped_column(Float)
    source_page: Mapped[int | None] = mapped_column(Integer)
    source_text: Mapped[str | None] = mapped_column(Text)
    validation_status: Mapped[StepStatus] = mapped_column(
        Enum(StepStatus, name="step_status", create_type=False), nullable=False, default=StepStatus.pending
    )
    validated_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    validated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    definition: Mapped[MetadataDefinition] = relationship(lazy="joined")


class DocumentTag(UUIDPk, TenantScoped, Base):
    __tablename__ = "document_tags"
    __table_args__ = (UniqueConstraint("document_id", "tag"), Index("ix_document_tags_tenant_tag", "tenant_id", "tag"))

    document_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    tag: Mapped[str] = mapped_column(String(80), nullable=False)


class DocumentRelation(UUIDPk, Timestamps, TenantScoped, Base):
    __tablename__ = "document_relations"
    __table_args__ = (UniqueConstraint("source_document_id", "target_document_id", "relation_type"),)

    source_document_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    target_document_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    relation_type: Mapped[str] = mapped_column(String(40), nullable=False)  # parent_of | related | replaces | ...
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))


class OcrPage(UUIDPk, TenantScoped, Base):
    __tablename__ = "ocr_pages"
    __table_args__ = (UniqueConstraint("document_id", "version_number", "page_number"),)

    document_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    page_number: Mapped[int] = mapped_column(Integer, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    method: Mapped[str] = mapped_column(String(30), nullable=False)  # text_layer | tesseract | plain_text
    confidence: Mapped[float | None] = mapped_column(Float)
    blocks: Mapped[list | None] = mapped_column(JSONB)  # word boxes when the engine provides them


class ProcessingJob(UUIDPk, Timestamps, TenantScoped, Base):
    """One pipeline execution step; unique per (document, version, step) for idempotency."""

    __tablename__ = "processing_jobs"
    __table_args__ = (UniqueConstraint("document_id", "version_number", "step"),)

    document_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    step: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[StepStatus] = mapped_column(
        Enum(StepStatus, name="step_status", create_type=False), nullable=False, default=StepStatus.pending
    )
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    error: Mapped[str | None] = mapped_column(Text)
    result: Mapped[dict | None] = mapped_column(JSONB)


class DocumentComment(UUIDPk, Timestamps, TenantScoped, Base):
    """Notes (private or shared annotations) and discussion threads on a document."""

    __tablename__ = "document_comments"
    __table_args__ = (Index("ix_document_comments_document", "document_id", "created_at"),
                      Index("ix_document_comments_author_id_fk", "author_id"),
                      Index("ix_document_comments_parent_id_fk", "parent_id"))

    document_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False)
    author_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False, default="discussion")  # note | discussion
    private: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)  # notes only: visible to the author
    parent_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("document_comments.id", ondelete="CASCADE"))
    body: Mapped[str] = mapped_column(Text, nullable=False)
    page: Mapped[int | None] = mapped_column(Integer)
    mentions: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    # sticky notes laid over a page (red | yellow | white) — stored here, the file and its checksum never change
    color: Mapped[str | None] = mapped_column(String(10))
    pos_x: Mapped[float | None] = mapped_column(Float)  # 0..1 of the page width
    pos_y: Mapped[float | None] = mapped_column(Float)  # 0..1 of the page height


class DocumentRequest(UUIDPk, Timestamps, TenantScoped, Base):
    """A document sent to a colleague for information or to ask for (complementary) information."""

    __tablename__ = "document_requests"
    __table_args__ = (Index("ix_document_requests_to", "tenant_id", "to_user_id", "status"),
                      Index("ix_document_requests_from_user_id_fk", "from_user_id"),
                      Index("ix_document_requests_document_id_fk", "document_id"))

    document_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False)
    from_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    to_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False, default="request")  # info | request
    message: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="open")  # open | answered | closed
    response: Mapped[str | None] = mapped_column(Text)
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reminded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
