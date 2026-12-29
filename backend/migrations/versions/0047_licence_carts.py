"""licence carts (several lines requested and decided together) and the intelligent support agent

Revision ID: 0047
Revises: 0046
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0047'
down_revision = '0046'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('licence_requests', sa.Column('cart_id', postgresql.UUID(as_uuid=True), nullable=True))
    op.create_index('ix_licence_requests_cart', 'licence_requests', ['tenant_id', 'cart_id'])
    op.add_column('support_tickets', sa.Column('handled_by', sa.String(length=10), server_default='human', nullable=False))
    op.add_column('support_tickets', sa.Column('escalated_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('support_tickets', sa.Column('agent_turns', sa.Integer(), server_default='0', nullable=False))
    op.alter_column('support_messages', 'author_id', existing_type=postgresql.UUID(as_uuid=True), nullable=True)
    op.add_column('support_messages', sa.Column('author_kind', sa.String(length=10), server_default='user', nullable=False))
    op.add_column('support_messages', sa.Column('extra', postgresql.JSONB(astext_type=sa.Text()), nullable=True))


def downgrade() -> None:
    op.drop_column('support_messages', 'extra')
    op.drop_column('support_messages', 'author_kind')
    op.alter_column('support_messages', 'author_id', existing_type=postgresql.UUID(as_uuid=True), nullable=False)
    op.drop_column('support_tickets', 'agent_turns')
    op.drop_column('support_tickets', 'escalated_at')
    op.drop_column('support_tickets', 'handled_by')
    op.drop_index('ix_licence_requests_cart', table_name='licence_requests')
    op.drop_column('licence_requests', 'cart_id')
