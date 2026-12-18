SET search_path TO smartged, public, extensions;
CREATE TABLE document_comments (
    id UUID NOT NULL, 
    tenant_id UUID NOT NULL, 
    document_id UUID NOT NULL, 
    author_id UUID NOT NULL, 
    kind VARCHAR(20) NOT NULL, 
    private BOOLEAN NOT NULL, 
    parent_id UUID, 
    body TEXT NOT NULL, 
    page INTEGER, 
    mentions JSONB NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_document_comments PRIMARY KEY (id), 
    CONSTRAINT fk_document_comments_author_id_users FOREIGN KEY(author_id) REFERENCES users (id), 
    CONSTRAINT fk_document_comments_document_id_documents FOREIGN KEY(document_id) REFERENCES documents (id) ON DELETE CASCADE, 
    CONSTRAINT fk_document_comments_parent_id_document_comments FOREIGN KEY(parent_id) REFERENCES document_comments (id) ON DELETE CASCADE, 
    CONSTRAINT fk_document_comments_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE
);

CREATE INDEX ix_document_comments_document ON document_comments (document_id, created_at);

CREATE INDEX ix_document_comments_author_id_fk ON document_comments (author_id);

CREATE INDEX ix_document_comments_parent_id_fk ON document_comments (parent_id);

CREATE INDEX ix_document_comments_tenant_id ON document_comments (tenant_id);

ALTER TABLE document_comments ENABLE ROW LEVEL SECURITY;

ALTER TABLE document_comments FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON document_comments USING (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid))) WITH CHECK (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid)));
UPDATE smartged.alembic_version SET version_num='0017' WHERE smartged.alembic_version.version_num = '0016';
GRANT SELECT, INSERT, UPDATE, DELETE ON smartged.document_comments TO smartged_app;
