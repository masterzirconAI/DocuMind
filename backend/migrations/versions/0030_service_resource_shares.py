"""Explicit cross-service reference sharing.

Revision ID: 0030
Revises: 0029
"""
from alembic import op
import sqlalchemy as sa


revision = "0030"
down_revision = "0029"
branch_labels = None
depends_on = None

BYPASS = "((select current_setting('app.bypass_rls', true)) = 'on')"
OWN = "(tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid))"


def upgrade() -> None:
    op.create_table(
        "service_resource_shares",
        sa.Column("service_id", sa.UUID(), nullable=False),
        sa.Column("resource_kind", sa.String(length=40), nullable=False),
        sa.Column("resource_id", sa.UUID(), nullable=False),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["tenant_id", "service_id"], ["tenant_services.tenant_id", "tenant_services.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tenant_id", "service_id", "resource_kind", "resource_id",
                            name="uq_service_resource_shares_target_resource"),
        sa.CheckConstraint("resource_kind IN ('document_type', 'object_type', 'business_object')",
                           name="ck_service_resource_shares_kind"),
    )
    op.create_index("ix_service_resource_shares_tenant_id", "service_resource_shares", ["tenant_id"])
    op.create_index("ix_service_resource_shares_resource", "service_resource_shares",
                    ["tenant_id", "resource_kind", "resource_id"])
    op.execute("ALTER TABLE service_resource_shares ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE service_resource_shares FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY tenant_isolation ON service_resource_shares "
        f"USING ({BYPASS} OR {OWN}) WITH CHECK ({BYPASS} OR {OWN})"
    )


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS tenant_isolation ON service_resource_shares")
    op.drop_table("service_resource_shares")
