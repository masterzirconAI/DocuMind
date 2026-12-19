"""Persist the generated certified PDF object reference.

Revision ID: 0028
Revises: 0027
"""
from alembic import op
import sqlalchemy as sa


revision = "0028"
down_revision = "0027"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("document_certifications", sa.Column("certified_storage_path", sa.String(length=1000), nullable=True))
    op.add_column("document_certifications", sa.Column("certified_sha256", sa.String(length=64), nullable=True))


def downgrade() -> None:
    op.drop_column("document_certifications", "certified_sha256")
    op.drop_column("document_certifications", "certified_storage_path")
