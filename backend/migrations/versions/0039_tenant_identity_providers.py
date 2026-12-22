"""organisation-level SSO: each tenant can have its own Google / Microsoft sign-in

Revision ID: 0039
Revises: 0038
"""
from alembic import op
import sqlalchemy as sa

revision = '0039'
down_revision = '0038'
branch_labels = None
depends_on = None

# Additive only: one tenant-scoped table under the usual RLS policy.
BYPASS = "((select current_setting('app.bypass_rls', true)) = 'on')"
OWN = "(tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid))"


def upgrade() -> None:
    op.create_table('tenant_identity_providers',
    sa.Column('provider', sa.String(length=20), nullable=False),
    sa.Column('enabled', sa.Boolean(), nullable=False),
    sa.Column('enforce', sa.Boolean(), nullable=False),
    sa.Column('client_id', sa.String(length=300), nullable=True),
    sa.Column('client_secret_encrypted', sa.Text(), nullable=True),
    sa.Column('client_secret_hint', sa.String(length=10), nullable=True),
    sa.Column('directory', sa.String(length=100), nullable=True),
    sa.Column('auto_provision', sa.Boolean(), nullable=False),
    sa.Column('last_test_status', sa.String(length=30), nullable=True),
    sa.Column('last_test_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('updated_by', sa.UUID(), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['updated_by'], ['users.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('tenant_id', 'provider'),
    )
    op.create_index('ix_tenant_identity_providers_updated_by_fk', 'tenant_identity_providers', ['updated_by'], unique=False)
    op.create_index(op.f('ix_tenant_identity_providers_tenant_id'), 'tenant_identity_providers', ['tenant_id'], unique=False)
    op.execute("ALTER TABLE tenant_identity_providers ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE tenant_identity_providers FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY tenant_isolation ON tenant_identity_providers USING ({BYPASS} OR {OWN}) "  # noqa: S608 - constants
               f"WITH CHECK ({BYPASS} OR {OWN})")


def downgrade() -> None:
    op.drop_table('tenant_identity_providers')
