"""infrastructure and storage

Revision ID: 0034
Revises: 0033
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0034'
down_revision = '0033'
branch_labels = None
depends_on = None

# Additive only: three new tables and one defaulted column on document_versions (existing rows → "available").
BYPASS = "((select current_setting('app.bypass_rls', true)) = 'on')"
OWN = "(tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid))"


def upgrade() -> None:
    op.create_table('storage_health_checks',
    sa.Column('kind', sa.String(length=20), nullable=False),
    sa.Column('provider', sa.String(length=30), nullable=False),
    sa.Column('status', sa.String(length=30), nullable=False),
    sa.Column('latency_ms', sa.Integer(), nullable=True),
    sa.Column('detail', sa.String(length=500), nullable=True),
    sa.Column('data', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('checked_by', sa.UUID(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.ForeignKeyConstraint(['checked_by'], ['users.id'], name=op.f('fk_storage_health_checks_checked_by_users'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_storage_health_checks'))
    )
    op.create_index('ix_storage_health_checks_checked_by_fk', 'storage_health_checks', ['checked_by'], unique=False)
    op.create_index('ix_storage_health_checks_kind_created', 'storage_health_checks', ['kind', 'created_at'], unique=False)
    op.create_table('system_storage_config',
    sa.Column('provider', sa.String(length=30), nullable=False),
    sa.Column('account_id', sa.String(length=64), nullable=True),
    sa.Column('endpoint_url', sa.String(length=300), nullable=True),
    sa.Column('bucket', sa.String(length=63), nullable=False),
    sa.Column('region', sa.String(length=40), nullable=False),
    sa.Column('protocol', sa.String(length=10), nullable=False),
    sa.Column('storage_mode', sa.String(length=20), nullable=False),
    sa.Column('access_key_id_encrypted', sa.Text(), nullable=True),
    sa.Column('secret_access_key_encrypted', sa.Text(), nullable=True),
    sa.Column('access_key_hint', sa.String(length=10), nullable=True),
    sa.Column('enabled', sa.Boolean(), nullable=False),
    sa.Column('last_test_status', sa.String(length=30), nullable=True),
    sa.Column('last_test_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('last_test_latency_ms', sa.Integer(), nullable=True),
    sa.Column('last_test_detail', sa.String(length=500), nullable=True),
    sa.Column('last_test_write_ok', sa.Boolean(), nullable=True),
    sa.Column('config_fingerprint', sa.String(length=64), nullable=True),
    sa.Column('updated_by', sa.UUID(), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['updated_by'], ['users.id'], name=op.f('fk_system_storage_config_updated_by_users'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_system_storage_config')),
    sa.UniqueConstraint('provider', name=op.f('uq_system_storage_config_provider'))
    )
    op.create_table('storage_operations',
    sa.Column('operation', sa.String(length=30), nullable=False),
    sa.Column('provider', sa.String(length=30), nullable=False),
    sa.Column('document_id', sa.UUID(), nullable=True),
    sa.Column('version_number', sa.Integer(), nullable=True),
    sa.Column('storage_key', sa.String(length=1000), nullable=False),
    sa.Column('sha256', sa.String(length=64), nullable=True),
    sa.Column('size', sa.Integer(), nullable=True),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('error', sa.String(length=500), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name=op.f('fk_storage_operations_tenant_id_tenants'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_storage_operations'))
    )
    op.create_index('ix_storage_operations_status', 'storage_operations', ['status'], unique=False)
    op.create_index('ix_storage_operations_tenant_created', 'storage_operations', ['tenant_id', 'created_at'], unique=False)
    op.create_index(op.f('ix_storage_operations_tenant_id'), 'storage_operations', ['tenant_id'], unique=False)
    op.add_column('document_versions', sa.Column('status', sa.String(length=20), server_default='available', nullable=False))
    op.execute("ALTER TABLE storage_operations ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE storage_operations FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY tenant_isolation ON storage_operations USING ({BYPASS} OR {OWN}) "  # noqa: S608 - constants
               f"WITH CHECK ({BYPASS} OR {OWN})")


def downgrade() -> None:
    op.drop_column('document_versions', 'status')
    op.drop_table('storage_operations')
    op.drop_table('system_storage_config')
    op.drop_table('storage_health_checks')
