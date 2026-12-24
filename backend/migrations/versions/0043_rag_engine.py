"""RAG engine: usage log (requests, tokens, latency, errors — no document content)

Revision ID: 0043
Revises: 0042
"""
from alembic import op
import sqlalchemy as sa

revision = '0043'
down_revision = '0042'
branch_labels = None
depends_on = None

BYPASS = "((select current_setting('app.bypass_rls', true)) = 'on')"
OWN = "(tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid))"


def upgrade() -> None:
    op.create_table('rag_usage_logs',
    sa.Column('tenant_id', sa.UUID(), nullable=True),
    sa.Column('user_id', sa.UUID(), nullable=True),
    sa.Column('kind', sa.String(length=20), nullable=False),
    sa.Column('provider', sa.String(length=120), nullable=False),
    sa.Column('model', sa.String(length=160), nullable=True),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('input_tokens', sa.Integer(), nullable=False),
    sa.Column('output_tokens', sa.Integer(), nullable=False),
    sa.Column('latency_ms', sa.Integer(), nullable=True),
    sa.Column('cost', sa.Float(), nullable=True),
    sa.Column('error', sa.String(length=500), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_rag_usage_logs_tenant_created', 'rag_usage_logs', ['tenant_id', 'created_at'])
    op.create_index('ix_rag_usage_logs_kind_created', 'rag_usage_logs', ['kind', 'created_at'])
    op.create_index('ix_rag_usage_logs_user_fk', 'rag_usage_logs', ['user_id'])
    op.execute("ALTER TABLE rag_usage_logs ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE rag_usage_logs FORCE ROW LEVEL SECURITY")
    # platform-level lines (tenant_id NULL, e.g. connection tests) are only visible with the platform bypass
    op.execute(f"CREATE POLICY tenant_isolation ON rag_usage_logs USING ({BYPASS} OR {OWN}) WITH CHECK ({BYPASS} OR {OWN})")  # noqa: S608


def downgrade() -> None:
    op.drop_table('rag_usage_logs')
