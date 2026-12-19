-- Applied to Supabase via MCP (migrations 0018 reports + 0019 reasons/follow-up/requests/default view). Source of truth: backend/migrations/versions/0018_reports.py, 0019_reasons_followup_requests.py
BEGIN;

CREATE SCHEMA IF NOT EXISTS smartged;

SET search_path TO smartged, public, extensions;

-- Running upgrade 0017 -> 0018

CREATE TABLE reports (
    id UUID NOT NULL, 
    tenant_id UUID NOT NULL, 
    owner_id UUID NOT NULL, 
    name VARCHAR(160) NOT NULL, 
    description VARCHAR(1000), 
    scope VARCHAR(20) NOT NULL, 
    audience JSONB, 
    definition JSONB NOT NULL, 
    share_status VARCHAR(20) NOT NULL, 
    share_decided_by UUID, 
    share_decided_at TIMESTAMP WITH TIME ZONE, 
    share_comment VARCHAR(1000), 
    pinned BOOLEAN NOT NULL, 
    position INTEGER NOT NULL, 
    last_run_at TIMESTAMP WITH TIME ZONE, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_reports PRIMARY KEY (id), 
    CONSTRAINT fk_reports_owner_id_users FOREIGN KEY(owner_id) REFERENCES users (id), 
    CONSTRAINT fk_reports_share_decided_by_users FOREIGN KEY(share_decided_by) REFERENCES users (id), 
    CONSTRAINT fk_reports_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE
);

CREATE INDEX ix_reports_owner_id_fk ON reports (owner_id);

CREATE INDEX ix_reports_share_decided_by_fk ON reports (share_decided_by);

CREATE INDEX ix_reports_tenant_scope ON reports (tenant_id, scope);

CREATE INDEX ix_reports_tenant_id ON reports (tenant_id);

ALTER TABLE reports ENABLE ROW LEVEL SECURITY;

ALTER TABLE reports FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON reports USING (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid))) WITH CHECK (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid)));

UPDATE smartged.alembic_version SET version_num='0018' WHERE smartged.alembic_version.version_num = '0017';

-- Running upgrade 0018 -> 0019

ALTER TABLE documents ADD COLUMN on_hold BOOLEAN DEFAULT 'false' NOT NULL;

ALTER TABLE documents ADD COLUMN status_reason TEXT;

ALTER TABLE documents ADD COLUMN status_reason_kind VARCHAR(20);

ALTER TABLE documents ADD COLUMN status_reason_by UUID;

ALTER TABLE documents ADD COLUMN status_reason_at TIMESTAMP WITH TIME ZONE;

ALTER TABLE documents ADD COLUMN follow_up_at TIMESTAMP WITH TIME ZONE;

ALTER TABLE documents ADD COLUMN follow_up_count INTEGER DEFAULT '0' NOT NULL;

ALTER TABLE documents ADD CONSTRAINT fk_documents_status_reason_by_users FOREIGN KEY(status_reason_by) REFERENCES users (id);

CREATE INDEX ix_documents_status_reason_by_fk ON documents (status_reason_by);

CREATE INDEX ix_documents_follow_up ON documents (follow_up_at) WHERE follow_up_at IS NOT NULL;

CREATE TABLE document_requests (
    document_id UUID NOT NULL, 
    from_user_id UUID NOT NULL, 
    to_user_id UUID NOT NULL, 
    kind VARCHAR(20) NOT NULL, 
    message TEXT NOT NULL, 
    status VARCHAR(20) NOT NULL, 
    response TEXT, 
    due_at TIMESTAMP WITH TIME ZONE, 
    answered_at TIMESTAMP WITH TIME ZONE, 
    reminded_at TIMESTAMP WITH TIME ZONE, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    tenant_id UUID NOT NULL, 
    CONSTRAINT pk_document_requests PRIMARY KEY (id), 
    CONSTRAINT fk_document_requests_document_id_documents FOREIGN KEY(document_id) REFERENCES documents (id) ON DELETE CASCADE, 
    CONSTRAINT fk_document_requests_from_user_id_users FOREIGN KEY(from_user_id) REFERENCES users (id), 
    CONSTRAINT fk_document_requests_to_user_id_users FOREIGN KEY(to_user_id) REFERENCES users (id), 
    CONSTRAINT fk_document_requests_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE
);

CREATE INDEX ix_document_requests_to ON document_requests (tenant_id, to_user_id, status);

CREATE INDEX ix_document_requests_from_user_id_fk ON document_requests (from_user_id);

CREATE INDEX ix_document_requests_document_id_fk ON document_requests (document_id);

CREATE INDEX ix_document_requests_tenant_id ON document_requests (tenant_id);

ALTER TABLE document_requests ENABLE ROW LEVEL SECURITY;

ALTER TABLE document_requests FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON document_requests USING (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid))) WITH CHECK (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid)));

SELECT set_config('app.bypass_rls', 'on', true);

INSERT INTO document_views (id, tenant_id, scope, owner_id, name, description, icon, filters, is_default, position, created_at, updated_at)
        SELECT gen_random_uuid(), t.id, 'tenant', NULL, 'Refusés ou en attente',
               'Documents refusés (y compris dans un workflow) ou mis en attente, avec leur motif', 'alert-triangle',
               '{"attention": true, "recursive": true, "meta": {}, "sort": "updated_at", "order": "desc", "mine": false}'::jsonb, false, -10, now(), now()
        FROM tenants t
        WHERE NOT EXISTS (SELECT 1 FROM document_views v WHERE v.tenant_id = t.id AND v.name = 'Refusés ou en attente');

UPDATE smartged.alembic_version SET version_num='0019' WHERE smartged.alembic_version.version_num = '0018';

COMMIT;

