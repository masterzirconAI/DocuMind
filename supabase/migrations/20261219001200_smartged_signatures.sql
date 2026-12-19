CREATE TABLE signature_requests (
    document_id UUID NOT NULL, 
    version_number INTEGER NOT NULL, 
    document_sha256 VARCHAR(64) NOT NULL, 
    title VARCHAR(300) NOT NULL, 
    message TEXT, 
    sequential BOOLEAN NOT NULL, 
    status VARCHAR(20) NOT NULL, 
    created_by UUID NOT NULL, 
    expires_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    reminder_days INTEGER NOT NULL, 
    completed_at TIMESTAMP WITH TIME ZONE, 
    signed_version_number INTEGER, 
    signed_sha256 VARCHAR(64), 
    cancelled_reason TEXT, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    tenant_id UUID NOT NULL, 
    CONSTRAINT pk_signature_requests PRIMARY KEY (id), 
    CONSTRAINT fk_signature_requests_created_by_users FOREIGN KEY(created_by) REFERENCES users (id), 
    CONSTRAINT fk_signature_requests_document_id_documents FOREIGN KEY(document_id) REFERENCES documents (id) ON DELETE CASCADE, 
    CONSTRAINT fk_signature_requests_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE
);
CREATE INDEX ix_signature_requests_created_by_fk ON signature_requests (created_by);
CREATE INDEX ix_signature_requests_document ON signature_requests (tenant_id, document_id);
CREATE INDEX ix_signature_requests_document_id_fk ON signature_requests (document_id);
CREATE INDEX ix_signature_requests_status ON signature_requests (status, expires_at);
CREATE INDEX ix_signature_requests_tenant_id ON signature_requests (tenant_id);
CREATE TABLE signature_signers (
    request_id UUID NOT NULL, 
    position INTEGER NOT NULL, 
    user_id UUID, 
    email VARCHAR(320) NOT NULL, 
    full_name VARCHAR(200) NOT NULL, 
    token_hash VARCHAR(64) NOT NULL, 
    status VARCHAR(20) NOT NULL, 
    notified_at TIMESTAMP WITH TIME ZONE, 
    last_reminder_at TIMESTAMP WITH TIME ZONE, 
    viewed_at TIMESTAMP WITH TIME ZONE, 
    signed_at TIMESTAMP WITH TIME ZONE, 
    declined_at TIMESTAMP WITH TIME ZONE, 
    decline_reason TEXT, 
    typed_name VARCHAR(200), 
    signature_image TEXT, 
    consent_text TEXT, 
    signed_document_sha256 VARCHAR(64), 
    ip_address VARCHAR(64), 
    user_agent VARCHAR(300), 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    id UUID NOT NULL, 
    tenant_id UUID NOT NULL, 
    CONSTRAINT pk_signature_signers PRIMARY KEY (id), 
    CONSTRAINT fk_signature_signers_request_id_signature_requests FOREIGN KEY(request_id) REFERENCES signature_requests (id) ON DELETE CASCADE, 
    CONSTRAINT fk_signature_signers_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE, 
    CONSTRAINT fk_signature_signers_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE SET NULL
);
CREATE INDEX ix_signature_signers_request ON signature_signers (request_id, position);
CREATE INDEX ix_signature_signers_tenant_id ON signature_signers (tenant_id);
CREATE INDEX ix_signature_signers_user_id_fk ON signature_signers (user_id);
CREATE UNIQUE INDEX uq_signature_signers_token_hash ON signature_signers (token_hash);
ALTER TABLE signature_requests ENABLE ROW LEVEL SECURITY;
ALTER TABLE signature_requests FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON signature_requests USING (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid))) WITH CHECK (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid)));
ALTER TABLE signature_signers ENABLE ROW LEVEL SECURITY;
ALTER TABLE signature_signers FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON signature_signers USING (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid))) WITH CHECK (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid)));
UPDATE smartged.alembic_version SET version_num='0023' WHERE smartged.alembic_version.version_num = '0022';
