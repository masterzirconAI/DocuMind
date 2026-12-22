"""tenant storage profiles: organisations choose R2, Amazon S3, Azure Blob or Azure Files for new documents

Revision ID: 0038
Revises: 0037
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0038'
down_revision = '0037'
branch_labels = None
depends_on = None

# Additive only: one tenant-scoped table under the usual RLS policy.
BYPASS = "((select current_setting('app.bypass_rls', true)) = 'on')"
OWN = "(tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid))"


def upgrade() -> None:
    op.create_table('tenant_storage_profiles',
    sa.Column('name', sa.String(length=120), nullable=False),
    sa.Column('provider', sa.String(length=20), nullable=False),
    sa.Column('settings', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('secrets_encrypted', sa.Text(), nullable=True),
    sa.Column('secret_hint', sa.String(length=10), nullable=True),
    sa.Column('is_active', sa.Boolean(), nullable=False),
    sa.Column('last_test_status', sa.String(length=30), nullable=True),
    sa.Column('last_test_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('last_test_detail', sa.String(length=500), nullable=True),
    sa.Column('last_test_latency_ms', sa.Integer(), nullable=True),
    sa.Column('tested_fingerprint', sa.String(length=64), nullable=True),
    sa.Column('created_by', sa.UUID(), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_tenant_storage_profiles_created_by_fk', 'tenant_storage_profiles', ['created_by'], unique=False)
    op.create_index(op.f('ix_tenant_storage_profiles_tenant_id'), 'tenant_storage_profiles', ['tenant_id'], unique=False)
    op.create_index('uq_tenant_storage_profiles_active', 'tenant_storage_profiles', ['tenant_id'], unique=True,
                    postgresql_where=sa.text('is_active'))
    op.execute("ALTER TABLE tenant_storage_profiles ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE tenant_storage_profiles FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY tenant_isolation ON tenant_storage_profiles USING ({BYPASS} OR {OWN}) "  # noqa: S608 - constants
               f"WITH CHECK ({BYPASS} OR {OWN})")


def downgrade() -> None:
    op.drop_table('tenant_storage_profiles')
