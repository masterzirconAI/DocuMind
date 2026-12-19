"""Optional service ownership for automation rules.

Revision ID: 0031
Revises: 0030
"""
from alembic import op
import sqlalchemy as sa


revision = "0031"
down_revision = "0030"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("event_rules", sa.Column("service_id", sa.UUID(), nullable=True))
    op.create_foreign_key("fk_event_rules_tenant_service", "event_rules", "tenant_services",
                          ["tenant_id", "service_id"], ["tenant_id", "id"], ondelete="RESTRICT")
    op.create_index("ix_event_rules_service_id", "event_rules", ["service_id"])


def downgrade() -> None:
    op.drop_index("ix_event_rules_service_id", table_name="event_rules")
    op.drop_constraint("fk_event_rules_tenant_service", "event_rules", type_="foreignkey")
    op.drop_column("event_rules", "service_id")
