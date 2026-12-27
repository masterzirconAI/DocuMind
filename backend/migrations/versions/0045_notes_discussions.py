"""sticky notes on documents (colour + position) and discussions on a document or a binder

Revision ID: 0045
Revises: 0044
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0045'
down_revision = '0044'
branch_labels = None
depends_on = None

BYPASS = "((select current_setting('app.bypass_rls', true)) = 'on')"
OWN = "(tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid))"


def _rls(table: str) -> None:
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY tenant_isolation ON {table} USING ({BYPASS} OR {OWN}) WITH CHECK ({BYPASS} OR {OWN})")  # noqa: S608


def upgrade() -> None:
    op.add_column('document_comments', sa.Column('color', sa.String(length=10), nullable=True))
    op.add_column('document_comments', sa.Column('pos_x', sa.Float(), nullable=True))
    op.add_column('document_comments', sa.Column('pos_y', sa.Float(), nullable=True))
    op.create_table('discussions',
    sa.Column('target_type', sa.String(length=20), nullable=False),
    sa.Column('target_ref', sa.String(length=300), nullable=False),
    sa.Column('target_label', sa.String(length=300), nullable=False),
    sa.Column('document_ids', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('title', sa.String(length=200), nullable=False),
    sa.Column('created_by', sa.UUID(), nullable=True),
    sa.Column('participants', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('status', sa.String(length=10), nullable=False),
    sa.Column('closed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('closed_by', sa.UUID(), nullable=True),
    sa.Column('conclusion', sa.Text(), nullable=True),
    sa.Column('last_message_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['closed_by'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_discussions_tenant_id', 'discussions', ['tenant_id'])
    op.create_index('ix_discussions_target', 'discussions', ['tenant_id', 'target_type', 'target_ref'])
    op.create_index('ix_discussions_created_by_fk', 'discussions', ['created_by'])
    op.create_index('ix_discussions_closed_by_fk', 'discussions', ['closed_by'])
    _rls('discussions')
    op.create_table('discussion_messages',
    sa.Column('discussion_id', sa.UUID(), nullable=False),
    sa.Column('author_id', sa.UUID(), nullable=True),
    sa.Column('body', sa.Text(), nullable=False),
    sa.Column('mentions', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('kind', sa.String(length=10), nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.ForeignKeyConstraint(['discussion_id'], ['discussions.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['author_id'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_discussion_messages_tenant_id', 'discussion_messages', ['tenant_id'])
    op.create_index('ix_discussion_messages_thread', 'discussion_messages', ['discussion_id', 'created_at'])
    op.create_index('ix_discussion_messages_author_fk', 'discussion_messages', ['author_id'])
    _rls('discussion_messages')


def downgrade() -> None:
    op.drop_table('discussion_messages')
    op.drop_table('discussions')
    op.drop_column('document_comments', 'pos_y')
    op.drop_column('document_comments', 'pos_x')
    op.drop_column('document_comments', 'color')
