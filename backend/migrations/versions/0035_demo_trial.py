"""demo trial: tenants.trial_ends_at + "demo" plan

Revision ID: 0035
Revises: 0034
"""
from alembic import op
import sqlalchemy as sa

revision = '0035'
down_revision = '0034'
branch_labels = None
depends_on = None

# Additive only: one nullable column (existing tenants keep NULL = not a trial) and one plan row.


def upgrade() -> None:
    op.add_column('tenants', sa.Column('trial_ends_at', sa.DateTime(timezone=True), nullable=True))
    op.create_index('ix_tenants_trial_ends_at', 'tenants', ['trial_ends_at'],
                    postgresql_where=sa.text('trial_ends_at IS NOT NULL'))
    op.execute("""
        INSERT INTO subscription_plans (id, code, name, description, max_users, max_storage_bytes,
                                        monthly_ai_credits, modules, is_active, created_at, updated_at)
        SELECT gen_random_uuid(), 'demo', 'Démo gratuite', 'Essai gratuit de 3 jours, créé depuis la page d''accueil',
               3, 1073741824, 200,
               '["ged", "ocr", "ai", "search", "workflows", "sharing", "reporting"]'::jsonb, true, now(), now()
        WHERE NOT EXISTS (SELECT 1 FROM subscription_plans WHERE code = 'demo')
    """)


def downgrade() -> None:
    op.drop_index('ix_tenants_trial_ends_at', table_name='tenants')
    op.drop_column('tenants', 'trial_ends_at')
