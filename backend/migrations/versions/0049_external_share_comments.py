"""comments left by external recipients on shared documents

Revision ID: 0049
Revises: 0048
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0049'
down_revision = '0048'
branch_labels = None
depends_on = None

BYPASS = "((select current_setting('app.bypass_rls', true)) = 'on')"
OWN = "(tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid))"


def upgrade() -> None:
    op.create_table(
        'external_share_comments',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('tenant_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('tenants.id', ondelete='CASCADE'), nullable=False),
        sa.Column('share_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('external_shares.id', ondelete='CASCADE'), nullable=False),
        sa.Column('document_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('documents.id', ondelete='CASCADE'), nullable=False),
        sa.Column('author_name', sa.String(length=200), nullable=True),
        sa.Column('author_email', sa.String(length=320), nullable=False),
        sa.Column('body', sa.Text(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    )
    op.create_index('ix_external_share_comments_doc', 'external_share_comments', ['tenant_id', 'document_id', 'created_at'])
    op.create_index('ix_external_share_comments_share_fk', 'external_share_comments', ['share_id'])
    op.create_index('ix_external_share_comments_tenant_id', 'external_share_comments', ['tenant_id'])
    op.execute("ALTER TABLE external_share_comments ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE external_share_comments FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY tenant_isolation ON external_share_comments USING ({BYPASS} OR {OWN}) WITH CHECK ({BYPASS} OR {OWN})")  # noqa: S608


def downgrade() -> None:
    op.drop_table('external_share_comments')
