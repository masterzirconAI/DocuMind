"""user administration: account lock-out, per-user module licences, background user imports

Revision ID: 0040
Revises: 0039
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0040'
down_revision = '0039'
branch_labels = None
depends_on = None

# Additive only: two nullable/defaulted columns on users, two tenant-scoped tables under the usual RLS policy.
BYPASS = "((select current_setting('app.bypass_rls', true)) = 'on')"
OWN = "(tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid))"
def _ts() -> list[sa.Column]:
    return [sa.Column('id', sa.UUID(), nullable=False),
            sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
            sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
            sa.Column('tenant_id', sa.UUID(), nullable=False)]


def _rls(table: str) -> None:
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY tenant_isolation ON {table} USING ({BYPASS} OR {OWN}) WITH CHECK ({BYPASS} OR {OWN})")  # noqa: S608


def upgrade() -> None:
    op.add_column('users', sa.Column('failed_login_count', sa.Integer(), server_default='0', nullable=False))
    op.add_column('users', sa.Column('locked_until', sa.DateTime(timezone=True), nullable=True))

    op.create_table('user_module_licences',
    sa.Column('user_id', sa.UUID(), nullable=False),
    sa.Column('module', sa.String(length=60), nullable=False),
    sa.Column('assigned_by', sa.UUID(), nullable=True),
    *_ts(),
    sa.ForeignKeyConstraint(['assigned_by'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('tenant_id', 'user_id', 'module'),
    )
    op.create_index('ix_user_module_licences_user_id', 'user_module_licences', ['user_id'])
    op.create_index('ix_user_module_licences_assigned_by_fk', 'user_module_licences', ['assigned_by'])
    op.create_index(op.f('ix_user_module_licences_tenant_id'), 'user_module_licences', ['tenant_id'])
    _rls('user_module_licences')

    op.create_table('user_import_jobs',
    sa.Column('file_name', sa.String(length=255), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('send_invitations', sa.Boolean(), nullable=False),
    sa.Column('total', sa.Integer(), nullable=False),
    sa.Column('processed', sa.Integer(), nullable=False),
    sa.Column('created_count', sa.Integer(), nullable=False),
    sa.Column('skipped_count', sa.Integer(), nullable=False),
    sa.Column('failed_count', sa.Integer(), nullable=False),
    sa.Column('rows', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('results', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('error', sa.String(length=500), nullable=True),
    sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_by', sa.UUID(), nullable=True),
    *_ts(),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_user_import_jobs_created_by_fk', 'user_import_jobs', ['created_by'])
    op.create_index(op.f('ix_user_import_jobs_tenant_id'), 'user_import_jobs', ['tenant_id'])
    _rls('user_import_jobs')


def downgrade() -> None:
    op.drop_table('user_import_jobs')
    op.drop_table('user_module_licences')
    op.drop_column('users', 'locked_until')
    op.drop_column('users', 'failed_login_count')
