SET search_path TO smartged, public, extensions;
CREATE TABLE event_rules (
    name VARCHAR(160) NOT NULL, 
    event VARCHAR(60) NOT NULL, 
    conditions JSONB NOT NULL, 
    actions JSONB NOT NULL, 
    position INTEGER NOT NULL, 
    is_active BOOLEAN NOT NULL, 
    created_by UUID, 
    run_count INTEGER NOT NULL, 
    last_run_at TIMESTAMP WITH TIME ZONE, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    tenant_id UUID NOT NULL, 
    CONSTRAINT pk_event_rules PRIMARY KEY (id), 
    CONSTRAINT fk_event_rules_created_by_users FOREIGN KEY(created_by) REFERENCES users (id), 
    CONSTRAINT fk_event_rules_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE
);

CREATE INDEX ix_event_rules_created_by_fk ON event_rules (created_by);

CREATE INDEX ix_event_rules_event ON event_rules (tenant_id, event, is_active);

CREATE INDEX ix_event_rules_tenant_id ON event_rules (tenant_id);

CREATE TABLE event_rule_runs (
    rule_id UUID NOT NULL, 
    document_id UUID, 
    event VARCHAR(60) NOT NULL, 
    status VARCHAR(20) NOT NULL, 
    detail JSONB NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    id UUID NOT NULL, 
    tenant_id UUID NOT NULL, 
    CONSTRAINT pk_event_rule_runs PRIMARY KEY (id), 
    CONSTRAINT fk_event_rule_runs_document_id_documents FOREIGN KEY(document_id) REFERENCES documents (id) ON DELETE SET NULL, 
    CONSTRAINT fk_event_rule_runs_rule_id_event_rules FOREIGN KEY(rule_id) REFERENCES event_rules (id) ON DELETE CASCADE, 
    CONSTRAINT fk_event_rule_runs_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE
);

CREATE INDEX ix_event_rule_runs_document_id_fk ON event_rule_runs (document_id);

CREATE INDEX ix_event_rule_runs_rule ON event_rule_runs (rule_id, created_at);

CREATE INDEX ix_event_rule_runs_tenant_id ON event_rule_runs (tenant_id);

ALTER TABLE workflow_definitions ADD COLUMN kind VARCHAR(20) DEFAULT 'approval' NOT NULL;

ALTER TABLE workflow_definitions ADD COLUMN states JSONB DEFAULT '[]' NOT NULL;

ALTER TABLE workflow_definitions ADD COLUMN transitions JSONB DEFAULT '[]' NOT NULL;

ALTER TABLE workflow_instances ADD COLUMN kind VARCHAR(20) DEFAULT 'approval' NOT NULL;

ALTER TABLE workflow_instances ADD COLUMN current_state VARCHAR(60);

ALTER TABLE workflow_instances ADD COLUMN states JSONB DEFAULT '[]' NOT NULL;

ALTER TABLE workflow_instances ADD COLUMN transitions JSONB DEFAULT '[]' NOT NULL;

ALTER TABLE workflow_instances ADD COLUMN history JSONB DEFAULT '[]' NOT NULL;

ALTER TABLE event_rules ENABLE ROW LEVEL SECURITY;

ALTER TABLE event_rules FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON event_rules USING (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid))) WITH CHECK (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid)));

ALTER TABLE event_rule_runs ENABLE ROW LEVEL SECURITY;

ALTER TABLE event_rule_runs FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON event_rule_runs USING (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid))) WITH CHECK (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid)));
UPDATE smartged.alembic_version SET version_num='0015' WHERE smartged.alembic_version.version_num = '0014';
GRANT SELECT, INSERT, UPDATE, DELETE ON smartged.event_rules, smartged.event_rule_runs TO smartged_app;
