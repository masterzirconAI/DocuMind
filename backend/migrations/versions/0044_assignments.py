"""assignments: documents or binders sent to a person or an AI assistant for validation, review or information

Revision ID: 0044
Revises: 0043
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0044'
down_revision = '0043'
branch_labels = None
depends_on = None

BYPASS = "((select current_setting('app.bypass_rls', true)) = 'on')"
OWN = "(tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid))"


def upgrade() -> None:
    op.create_table('assignments',
    sa.Column('purpose', sa.String(length=20), nullable=False),
    sa.Column('target_type', sa.String(length=20), nullable=False),
    sa.Column('target_ref', sa.String(length=300), nullable=False),
    sa.Column('document_ids', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('assignee_kind', sa.String(length=10), nullable=False),
    sa.Column('assignee_user_id', sa.UUID(), nullable=True),
    sa.Column('assignee_agent', sa.String(length=60), nullable=True),
    sa.Column('created_by', sa.UUID(), nullable=True),
    sa.Column('instructions', sa.Text(), nullable=True),
    sa.Column('due_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('decision', sa.String(length=20), nullable=True),
    sa.Column('comment', sa.Text(), nullable=True),
    sa.Column('ai_result', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('preset', sa.String(length=120), nullable=True),
    sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.ForeignKeyConstraint(['assignee_user_id'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_assignments_tenant_id', 'assignments', ['tenant_id'])
    op.create_index('ix_assignments_assignee', 'assignments', ['tenant_id', 'assignee_user_id', 'status'])
    op.create_index('ix_assignments_target', 'assignments', ['tenant_id', 'target_type', 'target_ref'])
    op.create_index('ix_assignments_created_by_fk', 'assignments', ['created_by'])
    op.create_index('ix_assignments_assignee_fk', 'assignments', ['assignee_user_id'])
    op.execute("ALTER TABLE assignments ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE assignments FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY tenant_isolation ON assignments USING ({BYPASS} OR {OWN}) WITH CHECK ({BYPASS} OR {OWN})")  # noqa: S608


def downgrade() -> None:
    op.drop_table('assignments')
