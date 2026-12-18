CREATE SCHEMA IF NOT EXISTS smartged;
SET search_path TO smartged, public, extensions;
-- Running upgrade 0007 -> 0008
CREATE TABLE workflow_definitions (
    id UUID NOT NULL, 
    tenant_id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    name VARCHAR(160) NOT NULL, 
    description VARCHAR(1000), 
    is_active BOOLEAN NOT NULL, 
    version INTEGER NOT NULL, 
    trigger JSONB NOT NULL, 
    steps JSONB NOT NULL, 
    reject_document BOOLEAN NOT NULL, 
    created_by UUID, 
    CONSTRAINT pk_workflow_definitions PRIMARY KEY (id), 
    CONSTRAINT fk_workflow_definitions_created_by_users FOREIGN KEY(created_by) REFERENCES users (id), 
    CONSTRAINT fk_workflow_definitions_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE
);
CREATE INDEX ix_workflow_definitions_created_by_fk ON workflow_definitions (created_by);
CREATE INDEX ix_workflow_definitions_tenant_id ON workflow_definitions (tenant_id);
CREATE TYPE workflow_instance_status AS ENUM ('running', 'approved', 'rejected', 'cancelled');
CREATE TABLE workflow_instances (
    id UUID NOT NULL, 
    tenant_id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    definition_id UUID, 
    definition_name VARCHAR(160) NOT NULL, 
    definition_version INTEGER NOT NULL, 
    document_id UUID NOT NULL, 
    status workflow_instance_status NOT NULL, 
    current_step INTEGER NOT NULL, 
    steps JSONB NOT NULL, 
    reject_document BOOLEAN NOT NULL, 
    started_by UUID, 
    trigger VARCHAR(20) NOT NULL, 
    finished_at TIMESTAMP WITH TIME ZONE, 
    CONSTRAINT pk_workflow_instances PRIMARY KEY (id), 
    CONSTRAINT fk_workflow_instances_definition_id_workflow_definitions FOREIGN KEY(definition_id) REFERENCES workflow_definitions (id) ON DELETE SET NULL, 
    CONSTRAINT fk_workflow_instances_document_id_documents FOREIGN KEY(document_id) REFERENCES documents (id) ON DELETE CASCADE, 
    CONSTRAINT fk_workflow_instances_started_by_users FOREIGN KEY(started_by) REFERENCES users (id), 
    CONSTRAINT fk_workflow_instances_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE
);
CREATE INDEX ix_workflow_instances_definition_id_fk ON workflow_instances (definition_id);
CREATE INDEX ix_workflow_instances_document ON workflow_instances (document_id, status);
CREATE INDEX ix_workflow_instances_started_by_fk ON workflow_instances (started_by);
CREATE INDEX ix_workflow_instances_tenant_id ON workflow_instances (tenant_id);
CREATE TYPE workflow_task_status AS ENUM ('pending', 'approved', 'rejected', 'cancelled');
CREATE TABLE workflow_tasks (
    id UUID NOT NULL, 
    tenant_id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    instance_id UUID NOT NULL, 
    step_index INTEGER NOT NULL, 
    step_name VARCHAR(160) NOT NULL, 
    assignee_id UUID NOT NULL, 
    status workflow_task_status NOT NULL, 
    due_at TIMESTAMP WITH TIME ZONE, 
    reminded_at TIMESTAMP WITH TIME ZONE, 
    escalated_at TIMESTAMP WITH TIME ZONE, 
    is_escalation BOOLEAN NOT NULL, 
    decided_by UUID, 
    decided_at TIMESTAMP WITH TIME ZONE, 
    comment TEXT, 
    CONSTRAINT pk_workflow_tasks PRIMARY KEY (id), 
    CONSTRAINT fk_workflow_tasks_assignee_id_users FOREIGN KEY(assignee_id) REFERENCES users (id) ON DELETE CASCADE, 
    CONSTRAINT fk_workflow_tasks_decided_by_users FOREIGN KEY(decided_by) REFERENCES users (id), 
    CONSTRAINT fk_workflow_tasks_instance_id_workflow_instances FOREIGN KEY(instance_id) REFERENCES workflow_instances (id) ON DELETE CASCADE, 
    CONSTRAINT fk_workflow_tasks_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE
);
CREATE INDEX ix_workflow_tasks_assignee ON workflow_tasks (tenant_id, assignee_id, status);
CREATE INDEX ix_workflow_tasks_decided_by_fk ON workflow_tasks (decided_by);
CREATE INDEX ix_workflow_tasks_due ON workflow_tasks (status, due_at);
CREATE INDEX ix_workflow_tasks_instance ON workflow_tasks (instance_id, step_index);
CREATE INDEX ix_workflow_tasks_tenant_id ON workflow_tasks (tenant_id);
ALTER TABLE workflow_definitions ENABLE ROW LEVEL SECURITY;
ALTER TABLE workflow_definitions FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON workflow_definitions USING (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid))) WITH CHECK (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid)));
ALTER TABLE workflow_instances ENABLE ROW LEVEL SECURITY;
ALTER TABLE workflow_instances FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON workflow_instances USING (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid))) WITH CHECK (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid)));
ALTER TABLE workflow_tasks ENABLE ROW LEVEL SECURITY;
ALTER TABLE workflow_tasks FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON workflow_tasks USING (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid))) WITH CHECK (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid)));
UPDATE smartged.alembic_version SET version_num='0008' WHERE smartged.alembic_version.version_num = '0007';
GRANT SELECT, INSERT, UPDATE, DELETE ON smartged.workflow_definitions, smartged.workflow_instances, smartged.workflow_tasks TO smartged_app;
