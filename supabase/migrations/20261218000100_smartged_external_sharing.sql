CREATE SCHEMA IF NOT EXISTS smartged;
SET search_path TO smartged, public, extensions;
-- Running upgrade 0008 -> 0009
CREATE TABLE external_shares (
    id UUID NOT NULL, 
    tenant_id UUID NOT NULL, 
    token_hash VARCHAR(64) NOT NULL, 
    created_by UUID NOT NULL, 
    recipient_email VARCHAR(320) NOT NULL, 
    recipient_name VARCHAR(200), 
    message TEXT, 
    mode VARCHAR(20) NOT NULL, 
    document_ids JSONB NOT NULL, 
    filter JSONB NOT NULL, 
    allow_download BOOLEAN NOT NULL, 
    password_hash VARCHAR(255), 
    expires_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    revoked_at TIMESTAMP WITH TIME ZONE, 
    revoked_by UUID, 
    email_status VARCHAR(20) NOT NULL, 
    last_accessed_at TIMESTAMP WITH TIME ZONE, 
    access_count INTEGER NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_external_shares PRIMARY KEY (id), 
    CONSTRAINT fk_external_shares_created_by_users FOREIGN KEY(created_by) REFERENCES users (id), 
    CONSTRAINT fk_external_shares_revoked_by_users FOREIGN KEY(revoked_by) REFERENCES users (id), 
    CONSTRAINT fk_external_shares_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE
);
CREATE UNIQUE INDEX uq_external_shares_token_hash ON external_shares (token_hash);
CREATE INDEX ix_external_shares_created_by_fk ON external_shares (created_by);
CREATE INDEX ix_external_shares_revoked_by_fk ON external_shares (revoked_by);
CREATE INDEX ix_external_shares_tenant_id ON external_shares (tenant_id);
CREATE TABLE external_share_accesses (
    id UUID NOT NULL, 
    tenant_id UUID NOT NULL, 
    share_id UUID NOT NULL, 
    document_id UUID, 
    action VARCHAR(20) NOT NULL, 
    ip_address VARCHAR(64), 
    user_agent VARCHAR(300), 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_external_share_accesses PRIMARY KEY (id), 
    CONSTRAINT fk_external_share_accesses_document_id_documents FOREIGN KEY(document_id) REFERENCES documents (id) ON DELETE SET NULL, 
    CONSTRAINT fk_external_share_accesses_share_id_external_shares FOREIGN KEY(share_id) REFERENCES external_shares (id) ON DELETE CASCADE, 
    CONSTRAINT fk_external_share_accesses_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE
);
CREATE INDEX ix_external_share_accesses_share ON external_share_accesses (share_id, created_at);
CREATE INDEX ix_external_share_accesses_document_id_fk ON external_share_accesses (document_id);
CREATE INDEX ix_external_share_accesses_tenant_id ON external_share_accesses (tenant_id);
ALTER TABLE external_shares ENABLE ROW LEVEL SECURITY;
ALTER TABLE external_shares FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON external_shares USING (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid))) WITH CHECK (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid)));
ALTER TABLE external_share_accesses ENABLE ROW LEVEL SECURITY;
ALTER TABLE external_share_accesses FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON external_share_accesses USING (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid))) WITH CHECK (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid)));
UPDATE smartged.alembic_version SET version_num='0009' WHERE smartged.alembic_version.version_num = '0008';
GRANT SELECT, INSERT, UPDATE, DELETE ON smartged.external_shares, smartged.external_share_accesses TO smartged_app;
