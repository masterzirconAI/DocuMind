-- 0045 : notes colorées posées sur les documents + discussions sur un document ou un classeur (Supabase, schéma smartged) — appliquée le 27/12/2026
SET LOCAL search_path TO smartged, extensions, public;
SET LOCAL app.bypass_rls = 'on';

-- Running upgrade 0044 -> 0045

ALTER TABLE document_comments ADD COLUMN color VARCHAR(10);

ALTER TABLE document_comments ADD COLUMN pos_x FLOAT;

ALTER TABLE document_comments ADD COLUMN pos_y FLOAT;

CREATE TABLE discussions (
    target_type VARCHAR(20) NOT NULL, 
    target_ref VARCHAR(300) NOT NULL, 
    target_label VARCHAR(300) NOT NULL, 
    document_ids JSONB NOT NULL, 
    title VARCHAR(200) NOT NULL, 
    created_by UUID, 
    participants JSONB NOT NULL, 
    status VARCHAR(10) NOT NULL, 
    closed_at TIMESTAMP WITH TIME ZONE, 
    closed_by UUID, 
    conclusion TEXT, 
    last_message_at TIMESTAMP WITH TIME ZONE, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    tenant_id UUID NOT NULL, 
    CONSTRAINT pk_discussions PRIMARY KEY (id), 
    CONSTRAINT fk_discussions_created_by_users FOREIGN KEY(created_by) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT fk_discussions_closed_by_users FOREIGN KEY(closed_by) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT fk_discussions_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE
);

CREATE INDEX ix_discussions_tenant_id ON discussions (tenant_id);

CREATE INDEX ix_discussions_target ON discussions (tenant_id, target_type, target_ref);

CREATE INDEX ix_discussions_created_by_fk ON discussions (created_by);

CREATE INDEX ix_discussions_closed_by_fk ON discussions (closed_by);

ALTER TABLE discussions ENABLE ROW LEVEL SECURITY;

ALTER TABLE discussions FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON discussions USING (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid))) WITH CHECK (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid)));

CREATE TABLE discussion_messages (
    discussion_id UUID NOT NULL, 
    author_id UUID, 
    body TEXT NOT NULL, 
    mentions JSONB NOT NULL, 
    kind VARCHAR(10) NOT NULL, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    tenant_id UUID NOT NULL, 
    CONSTRAINT pk_discussion_messages PRIMARY KEY (id), 
    CONSTRAINT fk_discussion_messages_discussion_id_discussions FOREIGN KEY(discussion_id) REFERENCES discussions (id) ON DELETE CASCADE, 
    CONSTRAINT fk_discussion_messages_author_id_users FOREIGN KEY(author_id) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT fk_discussion_messages_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE
);

CREATE INDEX ix_discussion_messages_tenant_id ON discussion_messages (tenant_id);

CREATE INDEX ix_discussion_messages_thread ON discussion_messages (discussion_id, created_at);

CREATE INDEX ix_discussion_messages_author_fk ON discussion_messages (author_id);

ALTER TABLE discussion_messages ENABLE ROW LEVEL SECURITY;

ALTER TABLE discussion_messages FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON discussion_messages USING (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid))) WITH CHECK (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid)));

UPDATE smartged.alembic_version SET version_num='0045' WHERE smartged.alembic_version.version_num = '0044';



GRANT SELECT, INSERT, UPDATE, DELETE ON discussions, discussion_messages TO smartged_app;
