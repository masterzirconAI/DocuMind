"""Tenant services and explicit user assignments.

Revision ID: 0024
Revises: 0023
"""
from alembic import op
import sqlalchemy as sa


revision = "0024"
down_revision = "0023"
branch_labels = None
depends_on = None

BYPASS = "((select current_setting('app.bypass_rls', true)) = 'on')"
OWN = "(tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid))"


def upgrade() -> None:
    op.create_table(
        "tenant_services",
        sa.Column("code", sa.String(length=60), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("description", sa.String(length=1000), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tenant_id", "code", name="uq_tenant_services_tenant_code"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_tenant_services_tenant_id_id"),
    )
    op.create_index("ix_tenant_services_tenant_id", "tenant_services", ["tenant_id"])
    op.create_index("ix_tenant_services_tenant_active", "tenant_services", ["tenant_id", "is_active"])

    op.create_table(
        "tenant_service_members",
        sa.Column("service_id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id", "service_id"], ["tenant_services.tenant_id", "tenant_services.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["tenant_id", "user_id"], ["user_tenants.tenant_id", "user_tenants.user_id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tenant_id", "service_id", "user_id", name="uq_tenant_service_members_assignment"),
    )
    op.create_index("ix_tenant_service_members_tenant_id", "tenant_service_members", ["tenant_id"])
    op.create_index("ix_tenant_service_members_user", "tenant_service_members", ["tenant_id", "user_id"])

    # Add service permissions to the global catalogue and existing tenant-admin roles.
    for action in ("create", "read", "update", "delete", "manage_members"):
        op.execute(
            "INSERT INTO permissions (id, code, resource, action) "
            "SELECT gen_random_uuid(), 'service:' || '" + action + "', 'service', '" + action + "' "
            "WHERE NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'service:' || '" + action + "')"
        )
    op.execute(
        """
        INSERT INTO role_permissions (id, tenant_id, role_id, permission_code)
        SELECT gen_random_uuid(), r.tenant_id, r.id, p.code
        FROM roles r
        JOIN permissions p ON p.code LIKE 'service:%'
        WHERE r.code = 'tenant_admin'
          AND NOT EXISTS (
              SELECT 1 FROM role_permissions rp
              WHERE rp.tenant_id = r.tenant_id
                AND rp.role_id = r.id
                AND rp.permission_code = p.code
          )
        """
    )

    for table in ("tenant_services", "tenant_service_members"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY tenant_isolation ON {table} "
            f"USING ({BYPASS} OR {OWN}) WITH CHECK ({BYPASS} OR {OWN})"
        )


def downgrade() -> None:
    for table in ("tenant_service_members", "tenant_services"):
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table}")
        op.drop_table(table)
