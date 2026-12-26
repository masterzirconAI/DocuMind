-- 0044 : assignations (document ou classeur → personne ou assistant IA) (Supabase, schéma smartged) — appliquée le 26/12/2026
SET LOCAL search_path TO smartged, extensions, public;
SET LOCAL app.bypass_rls = 'on';


-- Running upgrade 0043 -> 0044

CREATE TABLE assignments (
    purpose VARCHAR(20) NOT NULL, 
    target_type VARCHAR(20) NOT NULL, 
    target_ref VARCHAR(300) NOT NULL, 
    document_ids JSONB NOT NULL, 
    assignee_kind VARCHAR(10) NOT NULL, 
    assignee_user_id UUID, 
    assignee_agent VARCHAR(60), 
    created_by UUID, 
    instructions TEXT, 
    due_at TIMESTAMP WITH TIME ZONE, 
    status VARCHAR(20) NOT NULL, 
    decision VARCHAR(20), 
    comment TEXT, 
    ai_result JSONB, 
    preset VARCHAR(120), 
    completed_at TIMESTAMP WITH TIME ZONE, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    tenant_id UUID NOT NULL, 
    CONSTRAINT pk_assignments PRIMARY KEY (id), 
    CONSTRAINT fk_assignments_assignee_user_id_users FOREIGN KEY(assignee_user_id) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT fk_assignments_created_by_users FOREIGN KEY(created_by) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT fk_assignments_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE
);

CREATE INDEX ix_assignments_tenant_id ON assignments (tenant_id);

CREATE INDEX ix_assignments_assignee ON assignments (tenant_id, assignee_user_id, status);

CREATE INDEX ix_assignments_target ON assignments (tenant_id, target_type, target_ref);

CREATE INDEX ix_assignments_created_by_fk ON assignments (created_by);

CREATE INDEX ix_assignments_assignee_fk ON assignments (assignee_user_id);

ALTER TABLE assignments ENABLE ROW LEVEL SECURITY;

ALTER TABLE assignments FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON assignments USING (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid))) WITH CHECK (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid)));

UPDATE smartged.alembic_version SET version_num='0044' WHERE smartged.alembic_version.version_num = '0043';



GRANT SELECT, INSERT, UPDATE, DELETE ON assignments TO smartged_app;
