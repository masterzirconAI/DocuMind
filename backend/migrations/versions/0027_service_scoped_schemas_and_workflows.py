"""Optional service scope for business schemas and workflow definitions.

Revision ID: 0027
Revises: 0026
"""
from alembic import op
import sqlalchemy as sa


revision = "0027"
down_revision = "0026"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for table in ("document_types", "object_types", "business_objects", "workflow_definitions"):
        op.add_column(table, sa.Column("service_id", sa.UUID(), nullable=True))
        op.create_foreign_key(
            f"fk_{table}_tenant_service", table, "tenant_services",
            ["tenant_id", "service_id"], ["tenant_id", "id"], ondelete="RESTRICT",
        )
        op.create_index(f"ix_{table}_service_id", table, ["service_id"])


def downgrade() -> None:
    for table in ("workflow_definitions", "business_objects", "object_types", "document_types"):
        op.drop_index(f"ix_{table}_service_id", table_name=table)
        op.drop_constraint(f"fk_{table}_tenant_service", table, type_="foreignkey")
        op.drop_column(table, "service_id")
