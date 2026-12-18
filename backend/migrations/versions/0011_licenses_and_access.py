"""Pilot: licence grants per tenant, forced password change after a reset

Revision ID: 0011
Revises: 0010
"""
import sqlalchemy as sa
from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None

BYPASS = "((select current_setting('app.bypass_rls', true)) = 'on')"
OWN = "(tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid))"


def upgrade() -> None:
    op.add_column("users", sa.Column("must_change_password", sa.Boolean(), server_default="false", nullable=False))
    op.create_table(
        "license_grants",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("metric", sa.String(length=60), nullable=False),
        sa.Column("quantity", sa.BigInteger(), nullable=False),
        sa.Column("reason", sa.String(length=500), nullable=True),
        sa.Column("granted_by", sa.UUID(), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["granted_by"], ["users.id"], name=op.f("fk_license_grants_granted_by_users")),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name=op.f("fk_license_grants_tenant_id_tenants"),
                                ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_license_grants")),
    )
    op.create_index("ix_license_grants_granted_by_fk", "license_grants", ["granted_by"])
    op.create_index(op.f("ix_license_grants_tenant_id"), "license_grants", ["tenant_id"])
    op.execute("ALTER TABLE license_grants ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE license_grants FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY tenant_isolation ON license_grants USING ({BYPASS} OR {OWN}) WITH CHECK ({BYPASS} OR {OWN})")


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS tenant_isolation ON license_grants")
    op.drop_table("license_grants")
    op.drop_column("users", "must_change_password")
