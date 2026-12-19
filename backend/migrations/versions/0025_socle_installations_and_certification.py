"""Socle installation tracking and system document certification records.

Revision ID: 0025
Revises: 0024
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "0025"
down_revision = "0024"
branch_labels = None
depends_on = None

BYPASS = "((select current_setting('app.bypass_rls', true)) = 'on')"
OWN = "(tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid))"


def _rls(table: str) -> None:
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY tenant_isolation ON {table} "
        f"USING ({BYPASS} OR {OWN}) WITH CHECK ({BYPASS} OR {OWN})"
    )


def upgrade() -> None:
    installation_status = postgresql.ENUM(
        "pending", "planning", "applying", "completed", "completed_with_warnings",
        "failed", "rolling_back", "rolled_back", name="socle_installation_status", create_type=False
    )
    postgresql.ENUM("pending", "planning", "applying", "completed", "completed_with_warnings", "failed", "rolling_back", "rolled_back", name="socle_installation_status").create(op.get_bind(), checkfirst=True)

    op.create_table(
        "socle_installations",
        sa.Column("service_id", sa.UUID(), nullable=False),
        sa.Column("socle_code", sa.String(100), nullable=False),
        sa.Column("catalog_version", sa.String(40), nullable=False),
        sa.Column("status", installation_status, nullable=False, server_default="pending"),
        sa.Column("manifest_hash", sa.String(64), nullable=False),
        sa.Column("configuration", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("overrides", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["tenant_id", "service_id"], ["tenant_services.tenant_id", "tenant_services.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tenant_id", "service_id", "socle_code", name="uq_socle_installations_scope_code"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_socle_installations_tenant_id_id"),
    )
    op.create_index("ix_socle_installations_tenant_id", "socle_installations", ["tenant_id"])
    op.create_index("ix_socle_installations_tenant_status", "socle_installations", ["tenant_id", "status"])
    _rls("socle_installations")

    op.create_table(
        "socle_installation_items",
        sa.Column("installation_id", sa.UUID(), nullable=False),
        sa.Column("resource_key", sa.String(200), nullable=False),
        sa.Column("resource_kind", sa.String(60), nullable=False),
        sa.Column("target_id", sa.UUID(), nullable=True),
        sa.Column("action", sa.String(30), nullable=False),
        sa.Column("source_hash", sa.String(64), nullable=False),
        sa.Column("status", sa.String(30), nullable=False, server_default="pending"),
        sa.Column("details", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["tenant_id", "installation_id"], ["socle_installations.tenant_id", "socle_installations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tenant_id", "installation_id", "resource_key", name="uq_socle_installation_items_resource"),
    )
    op.create_index("ix_socle_installation_items_tenant_id", "socle_installation_items", ["tenant_id"])
    op.create_index("ix_socle_installation_items_installation", "socle_installation_items", ["tenant_id", "installation_id"])
    _rls("socle_installation_items")

    op.create_unique_constraint("uq_documents_tenant_id_id", "documents", ["tenant_id", "id"])

    op.create_table(
        "document_certifications",
        sa.Column("document_id", sa.UUID(), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("verification_id", sa.String(80), nullable=False),
        sa.Column("document_sha256", sa.String(64), nullable=False),
        sa.Column("metadata_sha256", sa.String(64), nullable=False),
        sa.Column("signature_algorithm", sa.String(40), nullable=False),
        sa.Column("key_reference", sa.String(500), nullable=False),
        sa.Column("signature", sa.Text(), nullable=False),
        sa.Column("status", sa.String(30), nullable=False, server_default="authentic"),
        sa.Column("visible_metadata", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_reason", sa.Text(), nullable=True),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["tenant_id", "document_id"], ["documents.tenant_id", "documents.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("verification_id", name="uq_document_certifications_verification_id"),
    )
    op.create_index("ix_document_certifications_tenant_id", "document_certifications", ["tenant_id"])
    op.create_index("ix_document_certifications_document_version", "document_certifications", ["tenant_id", "document_id", "version_number"])
    op.create_index("ix_document_certifications_status", "document_certifications", ["tenant_id", "status"])
    _rls("document_certifications")


def downgrade() -> None:
    for table in ("document_certifications", "socle_installation_items", "socle_installations"):
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table}")
        op.drop_table(table)
    op.drop_constraint("uq_documents_tenant_id_id", "documents", type_="unique")
    postgresql.ENUM(name="socle_installation_status").drop(op.get_bind(), checkfirst=True)
