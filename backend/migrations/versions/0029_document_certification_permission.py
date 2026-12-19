"""Permission for system document certification.

Revision ID: 0029
Revises: 0028
"""
from alembic import op


revision = "0029"
down_revision = "0028"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "INSERT INTO permissions (id, code, resource, action) "
        "SELECT gen_random_uuid(), 'document:certify', 'document', 'certify' "
        "WHERE NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'document:certify')"
    )
    op.execute(
        """
        INSERT INTO role_permissions (id, tenant_id, role_id, permission_code)
        SELECT gen_random_uuid(), r.tenant_id, r.id, 'document:certify'
        FROM roles r
        WHERE r.code = 'tenant_admin'
          AND NOT EXISTS (
              SELECT 1 FROM role_permissions rp
              WHERE rp.tenant_id = r.tenant_id
                AND rp.role_id = r.id
                AND rp.permission_code = 'document:certify'
          )
        """
    )


def downgrade() -> None:
    op.execute("DELETE FROM role_permissions WHERE permission_code = 'document:certify'")
    op.execute("DELETE FROM permissions WHERE code = 'document:certify'")
