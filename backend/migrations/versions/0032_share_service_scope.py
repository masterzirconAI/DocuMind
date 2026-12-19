"""External shares remember the service they were created in

Revision ID: 0032
Revises: 0031
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0032"
down_revision = "0031"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("external_shares", sa.Column("service_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.create_index("ix_external_shares_service_id", "external_shares", ["service_id"])
    op.create_foreign_key("fk_external_shares_service_id_tenant_services", "external_shares", "tenant_services",
                          ["service_id"], ["id"], ondelete="CASCADE")


def downgrade() -> None:
    op.drop_constraint("fk_external_shares_service_id_tenant_services", "external_shares", type_="foreignkey")
    op.drop_index("ix_external_shares_service_id", table_name="external_shares")
    op.drop_column("external_shares", "service_id")
