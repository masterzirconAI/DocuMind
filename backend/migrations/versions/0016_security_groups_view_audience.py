"""Security groups (document type rights) and view audiences (shared filters)

Revision ID: 0016
Revises: 0015
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("groups", sa.Column("document_type_scope", postgresql.JSONB(astext_type=sa.Text()), nullable=True))
    op.add_column("document_views", sa.Column("audience", postgresql.JSONB(astext_type=sa.Text()), nullable=True))


def downgrade() -> None:
    op.drop_column("document_views", "audience")
    op.drop_column("groups", "document_type_scope")
