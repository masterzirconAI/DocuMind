"""mobile app: enrolled phones and sign-ins approved from them

Revision ID: 0048
Revises: 0047
"""
from alembic import op
import sqlalchemy as sa

revision = '0048'
down_revision = '0047'
branch_labels = None
depends_on = None

# Additive only: two platform tables (identity is cross-tenant: no RLS, like users and user_sessions).


def upgrade() -> None:
    op.create_table('mobile_devices',
    sa.Column('user_id', sa.UUID(), nullable=False),
    sa.Column('name', sa.String(length=120), nullable=False),
    sa.Column('platform', sa.String(length=20), nullable=False),
    sa.Column('secret_hash', sa.String(length=64), nullable=False),
    sa.Column('push_token', sa.String(length=200), nullable=True),
    sa.Column('last_seen_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('secret_hash'),
    )
    op.create_index('ix_mobile_devices_user_id', 'mobile_devices', ['user_id'], unique=False)
    op.create_table('login_challenges',
    sa.Column('user_id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=True),
    sa.Column('kind', sa.String(length=10), nullable=False),
    sa.Column('via', sa.String(length=20), nullable=False),
    sa.Column('token_hash', sa.String(length=64), nullable=False),
    sa.Column('number', sa.Integer(), nullable=False),
    sa.Column('status', sa.String(length=10), nullable=False),
    sa.Column('device_name', sa.String(length=120), nullable=True),
    sa.Column('ip_address', sa.String(length=64), nullable=True),
    sa.Column('user_agent', sa.String(length=400), nullable=True),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('decided_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('decided_by', sa.UUID(), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['decided_by'], ['mobile_devices.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('token_hash'),
    )
    op.create_index('ix_login_challenges_user_id', 'login_challenges', ['user_id'], unique=False)
    op.create_index('ix_login_challenges_tenant_id', 'login_challenges', ['tenant_id'], unique=False)
    op.create_index('ix_login_challenges_decided_by', 'login_challenges', ['decided_by'], unique=False)
    op.add_column('user_sessions', sa.Column('device_id', sa.UUID(), nullable=True))
    op.create_foreign_key('fk_user_sessions_device_id_mobile_devices', 'user_sessions', 'mobile_devices', ['device_id'], ['id'], ondelete='CASCADE')
    op.create_index('ix_user_sessions_device_id', 'user_sessions', ['device_id'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_user_sessions_device_id', table_name='user_sessions')
    op.drop_constraint('fk_user_sessions_device_id_mobile_devices', 'user_sessions', type_='foreignkey')
    op.drop_column('user_sessions', 'device_id')
    op.drop_table('login_challenges')
    op.drop_table('mobile_devices')
