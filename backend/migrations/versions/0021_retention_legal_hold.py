"""Records management: retention rules per type, retention date/status and legal hold per document

Revision ID: 0021
Revises: 0020
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0021"
down_revision = "0020"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("document_types", sa.Column("retention_rule", postgresql.JSONB(astext_type=sa.Text()), nullable=True))
    op.add_column("documents", sa.Column("retention_until", sa.Date(), nullable=True))
    op.add_column("documents", sa.Column("retention_status", sa.String(length=30), nullable=True))
    op.add_column("documents", sa.Column("legal_hold", sa.Boolean(), server_default="false", nullable=False))
    op.add_column("documents", sa.Column("legal_hold_reason", sa.Text(), nullable=True))
    op.add_column("documents", sa.Column("legal_hold_by", sa.UUID(), nullable=True))
    op.add_column("documents", sa.Column("legal_hold_at", sa.DateTime(timezone=True), nullable=True))
    op.create_foreign_key(op.f("fk_documents_legal_hold_by_users"), "documents", "users", ["legal_hold_by"], ["id"])
    op.create_index("ix_documents_legal_hold_by_fk", "documents", ["legal_hold_by"])
    op.create_index("ix_documents_retention", "documents", ["tenant_id", "retention_until"],
                    postgresql_where=sa.text("retention_until IS NOT NULL"))


def downgrade() -> None:
    op.drop_index("ix_documents_retention", table_name="documents")
    op.drop_index("ix_documents_legal_hold_by_fk", table_name="documents")
    op.drop_constraint(op.f("fk_documents_legal_hold_by_users"), "documents", type_="foreignkey")
    for c in ("legal_hold_at", "legal_hold_by", "legal_hold_reason", "legal_hold", "retention_status", "retention_until"):
        op.drop_column("documents", c)
    op.drop_column("document_types", "retention_rule")
