"""AI agents and project management

Revision ID: 0033
Revises: 0032
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0033'
down_revision = '0032'
branch_labels = None
depends_on = None

BYPASS = "((select current_setting('app.bypass_rls', true)) = 'on')"
OWN = "(tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid))"
TENANT_TABLES = ['ai_agents', 'projects', 'project_members', 'project_milestones', 'project_risks', 'project_sprints', 'resource_assignments', 'project_daily_notes', 'project_tasks', 'project_task_dependencies']
GRANTS = {
    "tenant_admin": ["create", "read", "update", "delete", "administer"],
    "department_admin": ["read", "create", "update", "administer"],
    "document_manager": ["read"], "workflow_manager": ["read"],
    "standard_user": ["read", "create", "update"], "read_only": ["read"],
}


def upgrade() -> None:
    op.create_table('ai_agents',
    sa.Column('code', sa.String(length=60), nullable=False),
    sa.Column('name', sa.String(length=120), nullable=False),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('role', sa.String(length=200), nullable=False),
    sa.Column('system_prompt', sa.Text(), nullable=False),
    sa.Column('context', sa.Text(), nullable=True),
    sa.Column('provider_id', sa.UUID(), nullable=True),
    sa.Column('model', sa.String(length=120), nullable=True),
    sa.Column('tools', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('required_permissions', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('allowed_roles', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('sources', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('monthly_credit_quota', sa.Integer(), nullable=True),
    sa.Column('user_daily_message_quota', sa.Integer(), nullable=True),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('is_system', sa.Boolean(), nullable=False),
    sa.Column('icon', sa.String(length=40), nullable=True),
    sa.Column('created_by', sa.UUID(), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], name=op.f('fk_ai_agents_created_by_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['provider_id'], ['ai_providers.id'], name=op.f('fk_ai_agents_provider_id_ai_providers'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name=op.f('fk_ai_agents_tenant_id_tenants'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_ai_agents')),
    sa.UniqueConstraint('tenant_id', 'code', name='uq_ai_agents_tenant_code')
    )
    op.create_index('ix_ai_agents_created_by_fk', 'ai_agents', ['created_by'], unique=False)
    op.create_index('ix_ai_agents_provider_id_fk', 'ai_agents', ['provider_id'], unique=False)
    op.create_index(op.f('ix_ai_agents_tenant_id'), 'ai_agents', ['tenant_id'], unique=False)
    op.create_table('projects',
    sa.Column('code', sa.String(length=30), nullable=False),
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('methodology', sa.String(length=20), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('start_date', sa.Date(), nullable=True),
    sa.Column('end_date', sa.Date(), nullable=True),
    sa.Column('budget_amount', sa.Numeric(precision=14, scale=2), nullable=True),
    sa.Column('spent_amount', sa.Numeric(precision=14, scale=2), nullable=False),
    sa.Column('currency', sa.String(length=3), nullable=False),
    sa.Column('hourly_rate', sa.Numeric(precision=10, scale=2), nullable=True),
    sa.Column('sprint_length_days', sa.Integer(), nullable=False),
    sa.Column('owner_id', sa.UUID(), nullable=False),
    sa.Column('folder_id', sa.UUID(), nullable=True),
    sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.CheckConstraint("methodology IN ('v_cycle', 'scrum', 'kanban', 'hybrid')", name=op.f('ck_projects_methodology')),
    sa.CheckConstraint("status IN ('planned', 'active', 'on_hold', 'completed', 'cancelled')", name=op.f('ck_projects_status')),
    sa.ForeignKeyConstraint(['folder_id'], ['folders.id'], name=op.f('fk_projects_folder_id_folders'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['owner_id'], ['users.id'], name=op.f('fk_projects_owner_id_users')),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name=op.f('fk_projects_tenant_id_tenants'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_projects')),
    sa.UniqueConstraint('tenant_id', 'code', name='uq_projects_tenant_code')
    )
    op.create_index('ix_projects_folder_id_fk', 'projects', ['folder_id'], unique=False)
    op.create_index('ix_projects_owner_id_fk', 'projects', ['owner_id'], unique=False)
    op.create_index(op.f('ix_projects_tenant_id'), 'projects', ['tenant_id'], unique=False)
    op.create_index('ix_projects_tenant_status', 'projects', ['tenant_id', 'status'], unique=False)
    op.create_table('project_members',
    sa.Column('project_id', sa.UUID(), nullable=False),
    sa.Column('user_id', sa.UUID(), nullable=False),
    sa.Column('role', sa.String(length=20), nullable=False),
    sa.Column('weekly_capacity_hours', sa.Numeric(precision=5, scale=1), nullable=False),
    sa.Column('skills', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.CheckConstraint("role IN ('manager', 'member', 'viewer')", name=op.f('ck_project_members_role')),
    sa.ForeignKeyConstraint(['project_id'], ['projects.id'], name=op.f('fk_project_members_project_id_projects'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name=op.f('fk_project_members_tenant_id_tenants'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_project_members_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_project_members')),
    sa.UniqueConstraint('project_id', 'user_id', name='uq_project_members_project_user')
    )
    op.create_index(op.f('ix_project_members_tenant_id'), 'project_members', ['tenant_id'], unique=False)
    op.create_index('ix_project_members_user', 'project_members', ['tenant_id', 'user_id'], unique=False)
    op.create_table('project_milestones',
    sa.Column('project_id', sa.UUID(), nullable=False),
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('due_date', sa.Date(), nullable=False),
    sa.Column('reached_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.ForeignKeyConstraint(['project_id'], ['projects.id'], name=op.f('fk_project_milestones_project_id_projects'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name=op.f('fk_project_milestones_tenant_id_tenants'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_project_milestones'))
    )
    op.create_index('ix_project_milestones_project', 'project_milestones', ['project_id', 'due_date'], unique=False)
    op.create_index(op.f('ix_project_milestones_tenant_id'), 'project_milestones', ['tenant_id'], unique=False)
    op.create_table('project_risks',
    sa.Column('project_id', sa.UUID(), nullable=False),
    sa.Column('title', sa.String(length=300), nullable=False),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('probability', sa.Integer(), nullable=False),
    sa.Column('impact', sa.Integer(), nullable=False),
    sa.Column('score', sa.Integer(), sa.Computed('probability * impact', persisted=True), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('mitigation', sa.Text(), nullable=True),
    sa.Column('owner_id', sa.UUID(), nullable=True),
    sa.Column('due_date', sa.Date(), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.CheckConstraint("status IN ('open', 'mitigating', 'closed', 'occurred')", name=op.f('ck_project_risks_status')),
    sa.CheckConstraint('impact BETWEEN 1 AND 5', name=op.f('ck_project_risks_impact')),
    sa.CheckConstraint('probability BETWEEN 1 AND 5', name=op.f('ck_project_risks_probability')),
    sa.ForeignKeyConstraint(['owner_id'], ['users.id'], name=op.f('fk_project_risks_owner_id_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['project_id'], ['projects.id'], name=op.f('fk_project_risks_project_id_projects'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name=op.f('fk_project_risks_tenant_id_tenants'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_project_risks'))
    )
    op.create_index('ix_project_risks_owner_id_fk', 'project_risks', ['owner_id'], unique=False)
    op.create_index('ix_project_risks_project', 'project_risks', ['project_id', 'status'], unique=False)
    op.create_index(op.f('ix_project_risks_tenant_id'), 'project_risks', ['tenant_id'], unique=False)
    op.create_table('project_sprints',
    sa.Column('project_id', sa.UUID(), nullable=False),
    sa.Column('name', sa.String(length=120), nullable=False),
    sa.Column('goal', sa.Text(), nullable=True),
    sa.Column('start_date', sa.Date(), nullable=False),
    sa.Column('end_date', sa.Date(), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('committed_points', sa.Integer(), nullable=True),
    sa.Column('review_notes', sa.Text(), nullable=True),
    sa.Column('retrospective', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('closed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.CheckConstraint("status IN ('planned', 'active', 'closed')", name=op.f('ck_project_sprints_status')),
    sa.CheckConstraint('end_date >= start_date', name=op.f('ck_project_sprints_dates')),
    sa.ForeignKeyConstraint(['project_id'], ['projects.id'], name=op.f('fk_project_sprints_project_id_projects'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name=op.f('fk_project_sprints_tenant_id_tenants'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_project_sprints'))
    )
    op.create_index('ix_project_sprints_project', 'project_sprints', ['project_id', 'start_date'], unique=False)
    op.create_index(op.f('ix_project_sprints_tenant_id'), 'project_sprints', ['tenant_id'], unique=False)
    op.create_table('resource_assignments',
    sa.Column('project_id', sa.UUID(), nullable=False),
    sa.Column('user_id', sa.UUID(), nullable=False),
    sa.Column('start_date', sa.Date(), nullable=False),
    sa.Column('end_date', sa.Date(), nullable=False),
    sa.Column('allocation_percent', sa.Integer(), nullable=False),
    sa.Column('role', sa.String(length=120), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.CheckConstraint('allocation_percent BETWEEN 1 AND 100', name=op.f('ck_resource_assignments_allocation')),
    sa.CheckConstraint('end_date >= start_date', name=op.f('ck_resource_assignments_dates')),
    sa.ForeignKeyConstraint(['project_id'], ['projects.id'], name=op.f('fk_resource_assignments_project_id_projects'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name=op.f('fk_resource_assignments_tenant_id_tenants'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_resource_assignments_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_resource_assignments'))
    )
    op.create_index('ix_resource_assignments_project_id_fk', 'resource_assignments', ['project_id'], unique=False)
    op.create_index(op.f('ix_resource_assignments_tenant_id'), 'resource_assignments', ['tenant_id'], unique=False)
    op.create_index('ix_resource_assignments_user', 'resource_assignments', ['tenant_id', 'user_id', 'start_date'], unique=False)
    op.create_table('project_daily_notes',
    sa.Column('project_id', sa.UUID(), nullable=False),
    sa.Column('sprint_id', sa.UUID(), nullable=True),
    sa.Column('user_id', sa.UUID(), nullable=False),
    sa.Column('day', sa.Date(), nullable=False),
    sa.Column('yesterday', sa.Text(), nullable=True),
    sa.Column('today', sa.Text(), nullable=True),
    sa.Column('blockers', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.ForeignKeyConstraint(['project_id'], ['projects.id'], name=op.f('fk_project_daily_notes_project_id_projects'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['sprint_id'], ['project_sprints.id'], name=op.f('fk_project_daily_notes_sprint_id_project_sprints'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name=op.f('fk_project_daily_notes_tenant_id_tenants'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_project_daily_notes_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_project_daily_notes')),
    sa.UniqueConstraint('project_id', 'user_id', 'day', name='uq_project_daily_notes_person_day')
    )
    op.create_index('ix_project_daily_notes_sprint_id_fk', 'project_daily_notes', ['sprint_id'], unique=False)
    op.create_index(op.f('ix_project_daily_notes_tenant_id'), 'project_daily_notes', ['tenant_id'], unique=False)
    op.create_index('ix_project_daily_notes_user_id_fk', 'project_daily_notes', ['user_id'], unique=False)
    op.create_table('project_tasks',
    sa.Column('project_id', sa.UUID(), nullable=False),
    sa.Column('number', sa.Integer(), nullable=False),
    sa.Column('kind', sa.String(length=20), nullable=False),
    sa.Column('parent_id', sa.UUID(), nullable=True),
    sa.Column('title', sa.String(length=300), nullable=False),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('acceptance_criteria', sa.Text(), nullable=True),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('priority', sa.Integer(), nullable=False),
    sa.Column('assignee_id', sa.UUID(), nullable=True),
    sa.Column('sprint_id', sa.UUID(), nullable=True),
    sa.Column('milestone_id', sa.UUID(), nullable=True),
    sa.Column('story_points', sa.Integer(), nullable=True),
    sa.Column('estimate_hours', sa.Numeric(precision=7, scale=1), nullable=True),
    sa.Column('spent_hours', sa.Numeric(precision=7, scale=1), nullable=False),
    sa.Column('start_date', sa.Date(), nullable=True),
    sa.Column('due_date', sa.Date(), nullable=True),
    sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('position', sa.Integer(), nullable=False),
    sa.Column('tags', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('created_by', sa.UUID(), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.CheckConstraint("kind IN ('epic', 'story', 'task', 'bug', 'deliverable')", name=op.f('ck_project_tasks_kind')),
    sa.CheckConstraint("status IN ('backlog', 'todo', 'in_progress', 'review', 'blocked', 'done')", name=op.f('ck_project_tasks_status')),
    sa.CheckConstraint('priority BETWEEN 1 AND 4', name=op.f('ck_project_tasks_priority')),
    sa.ForeignKeyConstraint(['assignee_id'], ['users.id'], name=op.f('fk_project_tasks_assignee_id_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], name=op.f('fk_project_tasks_created_by_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['milestone_id'], ['project_milestones.id'], name=op.f('fk_project_tasks_milestone_id_project_milestones'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['parent_id'], ['project_tasks.id'], name=op.f('fk_project_tasks_parent_id_project_tasks'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['project_id'], ['projects.id'], name=op.f('fk_project_tasks_project_id_projects'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['sprint_id'], ['project_sprints.id'], name=op.f('fk_project_tasks_sprint_id_project_sprints'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name=op.f('fk_project_tasks_tenant_id_tenants'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_project_tasks')),
    sa.UniqueConstraint('project_id', 'number', name='uq_project_tasks_number')
    )
    op.create_index('ix_project_tasks_assignee', 'project_tasks', ['tenant_id', 'assignee_id', 'status'], unique=False)
    op.create_index('ix_project_tasks_board', 'project_tasks', ['project_id', 'status', 'position'], unique=False)
    op.create_index('ix_project_tasks_created_by_fk', 'project_tasks', ['created_by'], unique=False)
    op.create_index('ix_project_tasks_milestone_id_fk', 'project_tasks', ['milestone_id'], unique=False)
    op.create_index('ix_project_tasks_parent_id_fk', 'project_tasks', ['parent_id'], unique=False)
    op.create_index('ix_project_tasks_sprint_id_fk', 'project_tasks', ['sprint_id'], unique=False)
    op.create_index(op.f('ix_project_tasks_tenant_id'), 'project_tasks', ['tenant_id'], unique=False)
    op.create_table('project_task_dependencies',
    sa.Column('task_id', sa.UUID(), nullable=False),
    sa.Column('depends_on_id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.CheckConstraint('task_id <> depends_on_id', name=op.f('ck_project_task_dependencies_not_self')),
    sa.ForeignKeyConstraint(['depends_on_id'], ['project_tasks.id'], name=op.f('fk_project_task_dependencies_depends_on_id_project_tasks'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['task_id'], ['project_tasks.id'], name=op.f('fk_project_task_dependencies_task_id_project_tasks'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name=op.f('fk_project_task_dependencies_tenant_id_tenants'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_project_task_dependencies')),
    sa.UniqueConstraint('task_id', 'depends_on_id', name='uq_project_task_dependencies_pair')
    )
    op.create_index('ix_project_task_dependencies_depends_on_id_fk', 'project_task_dependencies', ['depends_on_id'], unique=False)
    op.create_index(op.f('ix_project_task_dependencies_tenant_id'), 'project_task_dependencies', ['tenant_id'], unique=False)
    op.add_column('lina_conversations', sa.Column('agent_id', sa.UUID(), nullable=True))
    op.create_index(op.f('ix_lina_conversations_agent_id'), 'lina_conversations', ['agent_id'], unique=False)
    op.create_foreign_key(op.f('fk_lina_conversations_agent_id_ai_agents'), 'lina_conversations', 'ai_agents', ['agent_id'], ['id'], ondelete='CASCADE')

    for table in TENANT_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY tenant_isolation ON {table} USING ({BYPASS} OR {OWN}) WITH CHECK ({BYPASS} OR {OWN})")
    # Constants only (no external input) — hence the S608 waivers.
    for action in ("create", "read", "update", "delete", "administer"):
        code = f"project:{action}"
        op.execute(f"INSERT INTO permissions (id, code, resource, action) SELECT gen_random_uuid(), '{code}', "  # noqa: S608
                   f"'project', '{action}' WHERE NOT EXISTS (SELECT 1 FROM permissions WHERE code = '{code}')")
    for role, actions in GRANTS.items():
        for action in actions:
            code = f"project:{action}"
            sql = ("INSERT INTO role_permissions (id, tenant_id, role_id, permission_code) "  # noqa: S608
                   f"SELECT gen_random_uuid(), r.tenant_id, r.id, '{code}' FROM roles r WHERE r.code = '{role}' "
                   f"AND NOT EXISTS (SELECT 1 FROM role_permissions rp WHERE rp.role_id = r.id AND rp.permission_code = '{code}')")
            op.execute(sql)


def downgrade() -> None:
    op.execute("DELETE FROM role_permissions WHERE permission_code LIKE 'project:%'")
    op.execute("DELETE FROM permissions WHERE code LIKE 'project:%'")
    op.drop_constraint("fk_lina_conversations_agent_id_ai_agents", "lina_conversations", type_="foreignkey")
    op.drop_index("ix_lina_conversations_agent_id", table_name="lina_conversations")
    op.drop_column("lina_conversations", "agent_id")
    for table in reversed(TENANT_TABLES):
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table}")
        op.drop_table(table)
