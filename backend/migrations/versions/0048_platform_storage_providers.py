"""platform storage: Amazon S3, Azure Blob and Azure Files next to Cloudflare R2 (generic settings + secrets)

Revision ID: 0048
Revises: 0047
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0048'
down_revision = '0047'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('system_storage_config', sa.Column('settings', postgresql.JSONB(astext_type=sa.Text()),
                                                     server_default=sa.text("'{}'::jsonb"), nullable=False))
    op.add_column('system_storage_config', sa.Column('secrets_encrypted', sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column('system_storage_config', 'secrets_encrypted')
    op.drop_column('system_storage_config', 'settings')
