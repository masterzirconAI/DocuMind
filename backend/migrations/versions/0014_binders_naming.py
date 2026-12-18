"""Binders (classeurs) by primary keyword and auto-generated names

Revision ID: 0014
Revises: 0013
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("document_types", sa.Column("binder_rule", postgresql.JSONB(astext_type=sa.Text()), nullable=True))
    op.add_column("document_types", sa.Column("title_template", sa.String(length=300), nullable=True))
    op.add_column("documents", sa.Column("binder", sa.String(length=300), nullable=True))
    op.add_column("documents", sa.Column("title_auto", sa.Boolean(), server_default="true", nullable=False))
    op.create_index("ix_documents_tenant_binder", "documents", ["tenant_id", "binder"])


def downgrade() -> None:
    op.drop_index("ix_documents_tenant_binder", table_name="documents")
    op.drop_column("documents", "title_auto")
    op.drop_column("documents", "binder")
    op.drop_column("document_types", "title_template")
    op.drop_column("document_types", "binder_rule")
