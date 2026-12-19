-- 0033 agents IA et gestion de projet (Supabase, schéma smartged)
SET LOCAL search_path TO smartged, extensions, public;
SET LOCAL app.bypass_rls = 'on';
-- Running upgrade 0032 -> 0033
CREATE TABLE ai_agents (
    code VARCHAR(60) NOT NULL, 
    name VARCHAR(120) NOT NULL, 
    description TEXT, 
    role VARCHAR(200) NOT NULL, 
    system_prompt TEXT NOT NULL, 
    context TEXT, 
    provider_id UUID, 
    model VARCHAR(120), 
    tools JSONB NOT NULL, 
    required_permissions JSONB NOT NULL, 
    allowed_roles JSONB NOT NULL, 
    sources JSONB NOT NULL, 
    monthly_credit_quota INTEGER, 
    user_daily_message_quota INTEGER, 
    status VARCHAR(20) NOT NULL, 
    is_system BOOLEAN NOT NULL, 
    icon VARCHAR(40), 
    created_by UUID, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    tenant_id UUID NOT NULL, 
    CONSTRAINT pk_ai_agents PRIMARY KEY (id), 
    CONSTRAINT fk_ai_agents_created_by_users FOREIGN KEY(created_by) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT fk_ai_agents_provider_id_ai_providers FOREIGN KEY(provider_id) REFERENCES ai_providers (id) ON DELETE SET NULL, 
    CONSTRAINT fk_ai_agents_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE, 
    CONSTRAINT uq_ai_agents_tenant_code UNIQUE (tenant_id, code)
);
CREATE INDEX ix_ai_agents_created_by_fk ON ai_agents (created_by);
CREATE INDEX ix_ai_agents_provider_id_fk ON ai_agents (provider_id);
CREATE INDEX ix_ai_agents_tenant_id ON ai_agents (tenant_id);
CREATE TABLE projects (
    code VARCHAR(30) NOT NULL, 
    name VARCHAR(200) NOT NULL, 
    description TEXT, 
    methodology VARCHAR(20) NOT NULL, 
    status VARCHAR(20) NOT NULL, 
    start_date DATE, 
    end_date DATE, 
    budget_amount NUMERIC(14, 2), 
    spent_amount NUMERIC(14, 2) NOT NULL, 
    currency VARCHAR(3) NOT NULL, 
    hourly_rate NUMERIC(10, 2), 
    sprint_length_days INTEGER NOT NULL, 
    owner_id UUID NOT NULL, 
    folder_id UUID, 
    deleted_at TIMESTAMP WITH TIME ZONE, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    tenant_id UUID NOT NULL, 
    CONSTRAINT pk_projects PRIMARY KEY (id), 
    CONSTRAINT ck_projects_methodology CHECK (methodology IN ('v_cycle', 'scrum', 'kanban', 'hybrid')), 
    CONSTRAINT ck_projects_status CHECK (status IN ('planned', 'active', 'on_hold', 'completed', 'cancelled')), 
    CONSTRAINT fk_projects_folder_id_folders FOREIGN KEY(folder_id) REFERENCES folders (id) ON DELETE SET NULL, 
    CONSTRAINT fk_projects_owner_id_users FOREIGN KEY(owner_id) REFERENCES users (id), 
    CONSTRAINT fk_projects_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE, 
    CONSTRAINT uq_projects_tenant_code UNIQUE (tenant_id, code)
);
CREATE INDEX ix_projects_folder_id_fk ON projects (folder_id);
CREATE INDEX ix_projects_owner_id_fk ON projects (owner_id);
CREATE INDEX ix_projects_tenant_id ON projects (tenant_id);
CREATE INDEX ix_projects_tenant_status ON projects (tenant_id, status);
CREATE TABLE project_members (
    project_id UUID NOT NULL, 
    user_id UUID NOT NULL, 
    role VARCHAR(20) NOT NULL, 
    weekly_capacity_hours NUMERIC(5, 1) NOT NULL, 
    skills JSONB NOT NULL, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    tenant_id UUID NOT NULL, 
    CONSTRAINT pk_project_members PRIMARY KEY (id), 
    CONSTRAINT ck_project_members_role CHECK (role IN ('manager', 'member', 'viewer')), 
    CONSTRAINT fk_project_members_project_id_projects FOREIGN KEY(project_id) REFERENCES projects (id) ON DELETE CASCADE, 
    CONSTRAINT fk_project_members_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE, 
    CONSTRAINT fk_project_members_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE, 
    CONSTRAINT uq_project_members_project_user UNIQUE (project_id, user_id)
);
CREATE INDEX ix_project_members_tenant_id ON project_members (tenant_id);
CREATE INDEX ix_project_members_user ON project_members (tenant_id, user_id);
CREATE TABLE project_milestones (
    project_id UUID NOT NULL, 
    name VARCHAR(200) NOT NULL, 
    description TEXT, 
    due_date DATE NOT NULL, 
    reached_at TIMESTAMP WITH TIME ZONE, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    tenant_id UUID NOT NULL, 
    CONSTRAINT pk_project_milestones PRIMARY KEY (id), 
    CONSTRAINT fk_project_milestones_project_id_projects FOREIGN KEY(project_id) REFERENCES projects (id) ON DELETE CASCADE, 
    CONSTRAINT fk_project_milestones_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE
);
CREATE INDEX ix_project_milestones_project ON project_milestones (project_id, due_date);
CREATE INDEX ix_project_milestones_tenant_id ON project_milestones (tenant_id);
CREATE TABLE project_risks (
    project_id UUID NOT NULL, 
    title VARCHAR(300) NOT NULL, 
    description TEXT, 
    probability INTEGER NOT NULL, 
    impact INTEGER NOT NULL, 
    score INTEGER GENERATED ALWAYS AS (probability * impact) STORED NOT NULL, 
    status VARCHAR(20) NOT NULL, 
    mitigation TEXT, 
    owner_id UUID, 
    due_date DATE, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    tenant_id UUID NOT NULL, 
    CONSTRAINT pk_project_risks PRIMARY KEY (id), 
    CONSTRAINT ck_project_risks_status CHECK (status IN ('open', 'mitigating', 'closed', 'occurred')), 
    CONSTRAINT ck_project_risks_impact CHECK (impact BETWEEN 1 AND 5), 
    CONSTRAINT ck_project_risks_probability CHECK (probability BETWEEN 1 AND 5), 
    CONSTRAINT fk_project_risks_owner_id_users FOREIGN KEY(owner_id) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT fk_project_risks_project_id_projects FOREIGN KEY(project_id) REFERENCES projects (id) ON DELETE CASCADE, 
    CONSTRAINT fk_project_risks_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE
);
CREATE INDEX ix_project_risks_owner_id_fk ON project_risks (owner_id);
CREATE INDEX ix_project_risks_project ON project_risks (project_id, status);
CREATE INDEX ix_project_risks_tenant_id ON project_risks (tenant_id);
CREATE TABLE project_sprints (
    project_id UUID NOT NULL, 
    name VARCHAR(120) NOT NULL, 
    goal TEXT, 
    start_date DATE NOT NULL, 
    end_date DATE NOT NULL, 
    status VARCHAR(20) NOT NULL, 
    committed_points INTEGER, 
    review_notes TEXT, 
    retrospective JSONB NOT NULL, 
    closed_at TIMESTAMP WITH TIME ZONE, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    tenant_id UUID NOT NULL, 
    CONSTRAINT pk_project_sprints PRIMARY KEY (id), 
    CONSTRAINT ck_project_sprints_status CHECK (status IN ('planned', 'active', 'closed')), 
    CONSTRAINT ck_project_sprints_dates CHECK (end_date >= start_date), 
    CONSTRAINT fk_project_sprints_project_id_projects FOREIGN KEY(project_id) REFERENCES projects (id) ON DELETE CASCADE, 
    CONSTRAINT fk_project_sprints_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE
);
CREATE INDEX ix_project_sprints_project ON project_sprints (project_id, start_date);
CREATE INDEX ix_project_sprints_tenant_id ON project_sprints (tenant_id);
CREATE TABLE resource_assignments (
    project_id UUID NOT NULL, 
    user_id UUID NOT NULL, 
    start_date DATE NOT NULL, 
    end_date DATE NOT NULL, 
    allocation_percent INTEGER NOT NULL, 
    role VARCHAR(120), 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    tenant_id UUID NOT NULL, 
    CONSTRAINT pk_resource_assignments PRIMARY KEY (id), 
    CONSTRAINT ck_resource_assignments_allocation CHECK (allocation_percent BETWEEN 1 AND 100), 
    CONSTRAINT ck_resource_assignments_dates CHECK (end_date >= start_date), 
    CONSTRAINT fk_resource_assignments_project_id_projects FOREIGN KEY(project_id) REFERENCES projects (id) ON DELETE CASCADE, 
    CONSTRAINT fk_resource_assignments_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE, 
    CONSTRAINT fk_resource_assignments_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);
CREATE INDEX ix_resource_assignments_project_id_fk ON resource_assignments (project_id);
CREATE INDEX ix_resource_assignments_tenant_id ON resource_assignments (tenant_id);
CREATE INDEX ix_resource_assignments_user ON resource_assignments (tenant_id, user_id, start_date);
CREATE TABLE project_daily_notes (
    project_id UUID NOT NULL, 
    sprint_id UUID, 
    user_id UUID NOT NULL, 
    day DATE NOT NULL, 
    yesterday TEXT, 
    today TEXT, 
    blockers TEXT, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    id UUID NOT NULL, 
    tenant_id UUID NOT NULL, 
    CONSTRAINT pk_project_daily_notes PRIMARY KEY (id), 
    CONSTRAINT fk_project_daily_notes_project_id_projects FOREIGN KEY(project_id) REFERENCES projects (id) ON DELETE CASCADE, 
    CONSTRAINT fk_project_daily_notes_sprint_id_project_sprints FOREIGN KEY(sprint_id) REFERENCES project_sprints (id) ON DELETE SET NULL, 
    CONSTRAINT fk_project_daily_notes_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE, 
    CONSTRAINT fk_project_daily_notes_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE, 
    CONSTRAINT uq_project_daily_notes_person_day UNIQUE (project_id, user_id, day)
);
CREATE INDEX ix_project_daily_notes_sprint_id_fk ON project_daily_notes (sprint_id);
CREATE INDEX ix_project_daily_notes_tenant_id ON project_daily_notes (tenant_id);
CREATE INDEX ix_project_daily_notes_user_id_fk ON project_daily_notes (user_id);
CREATE TABLE project_tasks (
    project_id UUID NOT NULL, 
    number INTEGER NOT NULL, 
    kind VARCHAR(20) NOT NULL, 
    parent_id UUID, 
    title VARCHAR(300) NOT NULL, 
    description TEXT, 
    acceptance_criteria TEXT, 
    status VARCHAR(20) NOT NULL, 
    priority INTEGER NOT NULL, 
    assignee_id UUID, 
    sprint_id UUID, 
    milestone_id UUID, 
    story_points INTEGER, 
    estimate_hours NUMERIC(7, 1), 
    spent_hours NUMERIC(7, 1) NOT NULL, 
    start_date DATE, 
    due_date DATE, 
    completed_at TIMESTAMP WITH TIME ZONE, 
    position INTEGER NOT NULL, 
    tags JSONB NOT NULL, 
    created_by UUID, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    tenant_id UUID NOT NULL, 
    CONSTRAINT pk_project_tasks PRIMARY KEY (id), 
    CONSTRAINT ck_project_tasks_kind CHECK (kind IN ('epic', 'story', 'task', 'bug', 'deliverable')), 
    CONSTRAINT ck_project_tasks_status CHECK (status IN ('backlog', 'todo', 'in_progress', 'review', 'blocked', 'done')), 
    CONSTRAINT ck_project_tasks_priority CHECK (priority BETWEEN 1 AND 4), 
    CONSTRAINT fk_project_tasks_assignee_id_users FOREIGN KEY(assignee_id) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT fk_project_tasks_created_by_users FOREIGN KEY(created_by) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT fk_project_tasks_milestone_id_project_milestones FOREIGN KEY(milestone_id) REFERENCES project_milestones (id) ON DELETE SET NULL, 
    CONSTRAINT fk_project_tasks_parent_id_project_tasks FOREIGN KEY(parent_id) REFERENCES project_tasks (id) ON DELETE SET NULL, 
    CONSTRAINT fk_project_tasks_project_id_projects FOREIGN KEY(project_id) REFERENCES projects (id) ON DELETE CASCADE, 
    CONSTRAINT fk_project_tasks_sprint_id_project_sprints FOREIGN KEY(sprint_id) REFERENCES project_sprints (id) ON DELETE SET NULL, 
    CONSTRAINT fk_project_tasks_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE, 
    CONSTRAINT uq_project_tasks_number UNIQUE (project_id, number)
);
CREATE INDEX ix_project_tasks_assignee ON project_tasks (tenant_id, assignee_id, status);
CREATE INDEX ix_project_tasks_board ON project_tasks (project_id, status, position);
CREATE INDEX ix_project_tasks_created_by_fk ON project_tasks (created_by);
CREATE INDEX ix_project_tasks_milestone_id_fk ON project_tasks (milestone_id);
CREATE INDEX ix_project_tasks_parent_id_fk ON project_tasks (parent_id);
CREATE INDEX ix_project_tasks_sprint_id_fk ON project_tasks (sprint_id);
CREATE INDEX ix_project_tasks_tenant_id ON project_tasks (tenant_id);
CREATE TABLE project_task_dependencies (
    task_id UUID NOT NULL, 
    depends_on_id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    id UUID NOT NULL, 
    tenant_id UUID NOT NULL, 
    CONSTRAINT pk_project_task_dependencies PRIMARY KEY (id), 
    CONSTRAINT ck_project_task_dependencies_not_self CHECK (task_id <> depends_on_id), 
    CONSTRAINT fk_project_task_dependencies_depends_on_id_project_tasks FOREIGN KEY(depends_on_id) REFERENCES project_tasks (id) ON DELETE CASCADE, 
    CONSTRAINT fk_project_task_dependencies_task_id_project_tasks FOREIGN KEY(task_id) REFERENCES project_tasks (id) ON DELETE CASCADE, 
    CONSTRAINT fk_project_task_dependencies_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE, 
    CONSTRAINT uq_project_task_dependencies_pair UNIQUE (task_id, depends_on_id)
);
CREATE INDEX ix_project_task_dependencies_depends_on_id_fk ON project_task_dependencies (depends_on_id);
CREATE INDEX ix_project_task_dependencies_tenant_id ON project_task_dependencies (tenant_id);
ALTER TABLE lina_conversations ADD COLUMN agent_id UUID;
CREATE INDEX ix_lina_conversations_agent_id ON lina_conversations (agent_id);
ALTER TABLE lina_conversations ADD CONSTRAINT fk_lina_conversations_agent_id_ai_agents FOREIGN KEY(agent_id) REFERENCES ai_agents (id) ON DELETE CASCADE;
DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['ai_agents', 'projects', 'project_members', 'project_milestones', 'project_risks', 'project_sprints', 'resource_assignments', 'project_daily_notes', 'project_tasks', 'project_task_dependencies'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format('CREATE POLICY tenant_isolation ON %I USING (((select current_setting(''app.bypass_rls'', true)) = ''on'') OR (tenant_id = (select nullif(current_setting(''app.tenant_id'', true), '''')::uuid))) WITH CHECK (((select current_setting(''app.bypass_rls'', true)) = ''on'') OR (tenant_id = (select nullif(current_setting(''app.tenant_id'', true), '''')::uuid)))', t);
  END LOOP;
END $$;
INSERT INTO permissions (id, code, resource, action)
SELECT gen_random_uuid(), 'project:' || a, 'project', a FROM unnest(ARRAY['create','read','update','delete','administer']) a
WHERE NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'project:' || a);
INSERT INTO role_permissions (id, tenant_id, role_id, permission_code)
SELECT gen_random_uuid(), r.tenant_id, r.id, g.perm
FROM (VALUES ('tenant_admin','project:create'),('tenant_admin','project:read'),('tenant_admin','project:update'),('tenant_admin','project:delete'),('tenant_admin','project:administer'),
             ('department_admin','project:read'),('department_admin','project:create'),('department_admin','project:update'),('department_admin','project:administer'),
             ('document_manager','project:read'),('workflow_manager','project:read'),
             ('standard_user','project:read'),('standard_user','project:create'),('standard_user','project:update'),('read_only','project:read')) g(role_code, perm)
JOIN roles r ON r.code = g.role_code
WHERE NOT EXISTS (SELECT 1 FROM role_permissions rp WHERE rp.role_id = r.id AND rp.permission_code = g.perm);
UPDATE alembic_version SET version_num='0033' WHERE version_num = '0032';
GRANT SELECT, INSERT, UPDATE, DELETE ON ai_agents, projects, project_members, project_milestones, project_risks, project_sprints, resource_assignments, project_daily_notes, project_tasks, project_task_dependencies TO smartged_app;
