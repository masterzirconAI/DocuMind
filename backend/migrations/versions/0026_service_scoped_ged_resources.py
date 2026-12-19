"""Optional service scope for folders and documents.

Revision ID: 0026
Revises: 0025

Existing resources remain tenant-global (service_id NULL). Service-scoped
resources are opt-in and remain visible alongside tenant-global resources
inside an explicitly selected service context.
"""
from alembic import op
import sqlalchemy as sa


revision = "0026"
down_revision = "0025"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("folders", sa.Column("service_id", sa.UUID(), nullable=True))
    op.add_column("documents", sa.Column("service_id", sa.UUID(), nullable=True))

    op.create_foreign_key(
        "fk_folders_tenant_service", "folders", "tenant_services",
        ["tenant_id", "service_id"], ["tenant_id", "id"], ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_documents_tenant_service", "documents", "tenant_services",
        ["tenant_id", "service_id"], ["tenant_id", "id"], ondelete="RESTRICT",
    )
    op.create_index("ix_folders_service_id", "folders", ["service_id"])
    op.create_index("ix_documents_service_id", "documents", ["service_id"])


def downgrade() -> None:
    op.drop_index("ix_documents_service_id", table_name="documents")
    op.drop_index("ix_folders_service_id", table_name="folders")
    op.drop_constraint("fk_documents_tenant_service", "documents", type_="foreignkey")
    op.drop_constraint("fk_folders_tenant_service", "folders", type_="foreignkey")
    op.drop_column("documents", "service_id")
    op.drop_column("folders", "service_id")
