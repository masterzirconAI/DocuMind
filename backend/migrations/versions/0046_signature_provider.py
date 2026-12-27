"""signature requests sent through an external provider (DocuSign)

Revision ID: 0046
Revises: 0045
"""
from alembic import op
import sqlalchemy as sa

revision = '0046'
down_revision = '0045'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('signature_requests', sa.Column('provider', sa.String(length=20), server_default='native', nullable=False))
    op.add_column('signature_requests', sa.Column('provider_ref', sa.String(length=120), nullable=True))
    op.add_column('signature_requests', sa.Column('provider_status', sa.String(length=40), nullable=True))


def downgrade() -> None:
    op.drop_column('signature_requests', 'provider_status')
    op.drop_column('signature_requests', 'provider_ref')
    op.drop_column('signature_requests', 'provider')
