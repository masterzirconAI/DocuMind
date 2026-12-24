

-- 0035 → 0041 : démo, domaines, SSO, stockage par organisation, SSO par organisation, gestion des utilisateurs, annonces
-- (Supabase, schéma smartged) — appliquées le 24/12/2026
SET LOCAL search_path TO smartged, extensions, public;
SET LOCAL app.bypass_rls = 'on';

-- Running upgrade 0034 -> 0035

ALTER TABLE tenants ADD COLUMN trial_ends_at TIMESTAMP WITH TIME ZONE;

CREATE INDEX ix_tenants_trial_ends_at ON tenants (trial_ends_at) WHERE trial_ends_at IS NOT NULL;

INSERT INTO subscription_plans (id, code, name, description, max_users, max_storage_bytes,
                                        monthly_ai_credits, modules, is_active, created_at, updated_at)
        SELECT gen_random_uuid(), 'demo', 'Démo gratuite', 'Essai gratuit de 3 jours, créé depuis la page d''accueil',
               3, 1073741824, 200,
               '["ged", "ocr", "ai", "search", "workflows", "sharing", "reporting"]'::jsonb, true, now(), now()
        WHERE NOT EXISTS (SELECT 1 FROM subscription_plans WHERE code = 'demo');

UPDATE smartged.alembic_version SET version_num='0035' WHERE smartged.alembic_version.version_num = '0034';

-- Running upgrade 0035 -> 0036

CREATE TABLE tenant_domains (
    domain VARCHAR(253) NOT NULL, 
    status VARCHAR(20) NOT NULL, 
    verification_token VARCHAR(64) NOT NULL, 
    verified_at TIMESTAMP WITH TIME ZONE, 
    verified_by VARCHAR(20), 
    added_by UUID, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    tenant_id UUID NOT NULL, 
    CONSTRAINT pk_tenant_domains PRIMARY KEY (id), 
    CONSTRAINT fk_tenant_domains_added_by_users FOREIGN KEY(added_by) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT fk_tenant_domains_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE, 
    CONSTRAINT uq_tenant_domains_domain UNIQUE (domain)
);

CREATE INDEX ix_tenant_domains_added_by_fk ON tenant_domains (added_by);

CREATE INDEX ix_tenant_domains_tenant_id ON tenant_domains (tenant_id);

ALTER TABLE tenant_domains ENABLE ROW LEVEL SECURITY;

ALTER TABLE tenant_domains FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON tenant_domains USING (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid))) WITH CHECK (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid)));

UPDATE smartged.alembic_version SET version_num='0036' WHERE smartged.alembic_version.version_num = '0035';

-- Running upgrade 0036 -> 0037

CREATE TABLE identity_providers (
    provider VARCHAR(20) NOT NULL, 
    enabled BOOLEAN NOT NULL, 
    client_id VARCHAR(300), 
    client_secret_encrypted TEXT, 
    client_secret_hint VARCHAR(10), 
    directory VARCHAR(100), 
    auto_provision BOOLEAN NOT NULL, 
    last_test_status VARCHAR(30), 
    last_test_at TIMESTAMP WITH TIME ZONE, 
    updated_by UUID, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_identity_providers PRIMARY KEY (id), 
    CONSTRAINT fk_identity_providers_updated_by_users FOREIGN KEY(updated_by) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT uq_identity_providers_provider UNIQUE (provider)
);

CREATE INDEX ix_identity_providers_updated_by_fk ON identity_providers (updated_by);

CREATE TABLE user_identities (
    user_id UUID NOT NULL, 
    provider VARCHAR(20) NOT NULL, 
    subject VARCHAR(255) NOT NULL, 
    email VARCHAR(320), 
    last_login_at TIMESTAMP WITH TIME ZONE, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_user_identities PRIMARY KEY (id), 
    CONSTRAINT fk_user_identities_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE, 
    CONSTRAINT uq_user_identities_provider_subject UNIQUE (provider, subject)
);

CREATE INDEX ix_user_identities_user_id ON user_identities (user_id);

UPDATE smartged.alembic_version SET version_num='0037' WHERE smartged.alembic_version.version_num = '0036';

-- Running upgrade 0037 -> 0038

CREATE TABLE tenant_storage_profiles (
    name VARCHAR(120) NOT NULL, 
    provider VARCHAR(20) NOT NULL, 
    settings JSONB NOT NULL, 
    secrets_encrypted TEXT, 
    secret_hint VARCHAR(10), 
    is_active BOOLEAN NOT NULL, 
    last_test_status VARCHAR(30), 
    last_test_at TIMESTAMP WITH TIME ZONE, 
    last_test_detail VARCHAR(500), 
    last_test_latency_ms INTEGER, 
    tested_fingerprint VARCHAR(64), 
    created_by UUID, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    tenant_id UUID NOT NULL, 
    CONSTRAINT pk_tenant_storage_profiles PRIMARY KEY (id), 
    CONSTRAINT fk_tenant_storage_profiles_created_by_users FOREIGN KEY(created_by) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT fk_tenant_storage_profiles_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE
);

CREATE INDEX ix_tenant_storage_profiles_created_by_fk ON tenant_storage_profiles (created_by);

CREATE INDEX ix_tenant_storage_profiles_tenant_id ON tenant_storage_profiles (tenant_id);

CREATE UNIQUE INDEX uq_tenant_storage_profiles_active ON tenant_storage_profiles (tenant_id) WHERE is_active;

ALTER TABLE tenant_storage_profiles ENABLE ROW LEVEL SECURITY;

ALTER TABLE tenant_storage_profiles FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON tenant_storage_profiles USING (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid))) WITH CHECK (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid)));

UPDATE smartged.alembic_version SET version_num='0038' WHERE smartged.alembic_version.version_num = '0037';

-- Running upgrade 0038 -> 0039

CREATE TABLE tenant_identity_providers (
    provider VARCHAR(20) NOT NULL, 
    enabled BOOLEAN NOT NULL, 
    enforce BOOLEAN NOT NULL, 
    client_id VARCHAR(300), 
    client_secret_encrypted TEXT, 
    client_secret_hint VARCHAR(10), 
    directory VARCHAR(100), 
    auto_provision BOOLEAN NOT NULL, 
    last_test_status VARCHAR(30), 
    last_test_at TIMESTAMP WITH TIME ZONE, 
    updated_by UUID, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    tenant_id UUID NOT NULL, 
    CONSTRAINT pk_tenant_identity_providers PRIMARY KEY (id), 
    CONSTRAINT fk_tenant_identity_providers_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE, 
    CONSTRAINT fk_tenant_identity_providers_updated_by_users FOREIGN KEY(updated_by) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT uq_tenant_identity_providers_tenant_id_provider UNIQUE (tenant_id, provider)
);

CREATE INDEX ix_tenant_identity_providers_updated_by_fk ON tenant_identity_providers (updated_by);

CREATE INDEX ix_tenant_identity_providers_tenant_id ON tenant_identity_providers (tenant_id);

ALTER TABLE tenant_identity_providers ENABLE ROW LEVEL SECURITY;

ALTER TABLE tenant_identity_providers FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON tenant_identity_providers USING (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid))) WITH CHECK (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid)));

UPDATE smartged.alembic_version SET version_num='0039' WHERE smartged.alembic_version.version_num = '0038';

-- Running upgrade 0039 -> 0040

ALTER TABLE users ADD COLUMN failed_login_count INTEGER DEFAULT '0' NOT NULL;

ALTER TABLE users ADD COLUMN locked_until TIMESTAMP WITH TIME ZONE;

CREATE TABLE user_module_licences (
    user_id UUID NOT NULL, 
    module VARCHAR(60) NOT NULL, 
    assigned_by UUID, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    tenant_id UUID NOT NULL, 
    CONSTRAINT pk_user_module_licences PRIMARY KEY (id), 
    CONSTRAINT fk_user_module_licences_assigned_by_users FOREIGN KEY(assigned_by) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT fk_user_module_licences_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE, 
    CONSTRAINT fk_user_module_licences_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE, 
    CONSTRAINT uq_user_module_licences_tenant_id_user_id_module UNIQUE (tenant_id, user_id, module)
);

CREATE INDEX ix_user_module_licences_user_id ON user_module_licences (user_id);

CREATE INDEX ix_user_module_licences_assigned_by_fk ON user_module_licences (assigned_by);

CREATE INDEX ix_user_module_licences_tenant_id ON user_module_licences (tenant_id);

ALTER TABLE user_module_licences ENABLE ROW LEVEL SECURITY;

ALTER TABLE user_module_licences FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON user_module_licences USING (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid))) WITH CHECK (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid)));

CREATE TABLE user_import_jobs (
    file_name VARCHAR(255) NOT NULL, 
    status VARCHAR(20) NOT NULL, 
    send_invitations BOOLEAN NOT NULL, 
    total INTEGER NOT NULL, 
    processed INTEGER NOT NULL, 
    created_count INTEGER NOT NULL, 
    skipped_count INTEGER NOT NULL, 
    failed_count INTEGER NOT NULL, 
    rows JSONB NOT NULL, 
    results JSONB NOT NULL, 
    error VARCHAR(500), 
    started_at TIMESTAMP WITH TIME ZONE, 
    finished_at TIMESTAMP WITH TIME ZONE, 
    created_by UUID, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    tenant_id UUID NOT NULL, 
    CONSTRAINT pk_user_import_jobs PRIMARY KEY (id), 
    CONSTRAINT fk_user_import_jobs_created_by_users FOREIGN KEY(created_by) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT fk_user_import_jobs_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE
);

CREATE INDEX ix_user_import_jobs_created_by_fk ON user_import_jobs (created_by);

CREATE INDEX ix_user_import_jobs_tenant_id ON user_import_jobs (tenant_id);

ALTER TABLE user_import_jobs ENABLE ROW LEVEL SECURITY;

ALTER TABLE user_import_jobs FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON user_import_jobs USING (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid))) WITH CHECK (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid)));

UPDATE smartged.alembic_version SET version_num='0040' WHERE smartged.alembic_version.version_num = '0039';

-- Running upgrade 0040 -> 0041

CREATE TABLE announcements (
    author_id UUID, 
    kind VARCHAR(20) NOT NULL, 
    severity VARCHAR(20) NOT NULL, 
    title VARCHAR(200) NOT NULL, 
    subject VARCHAR(200), 
    body TEXT NOT NULL, 
    response_required BOOLEAN NOT NULL, 
    audience JSONB NOT NULL, 
    status VARCHAR(20) NOT NULL, 
    expires_at TIMESTAMP WITH TIME ZONE, 
    closed_at TIMESTAMP WITH TIME ZONE, 
    recipient_count INTEGER NOT NULL, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    tenant_id UUID NOT NULL, 
    CONSTRAINT pk_announcements PRIMARY KEY (id), 
    CONSTRAINT fk_announcements_author_id_users FOREIGN KEY(author_id) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT fk_announcements_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE
);

CREATE INDEX ix_announcements_author_fk ON announcements (author_id);

CREATE INDEX ix_announcements_status ON announcements (tenant_id, status, created_at);

CREATE INDEX ix_announcements_tenant_id ON announcements (tenant_id);

ALTER TABLE announcements ENABLE ROW LEVEL SECURITY;

ALTER TABLE announcements FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON announcements USING (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid))) WITH CHECK (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid)));

CREATE TABLE announcement_recipients (
    announcement_id UUID NOT NULL, 
    user_id UUID NOT NULL, 
    seen_at TIMESTAMP WITH TIME ZONE, 
    acknowledged_at TIMESTAMP WITH TIME ZONE, 
    response TEXT, 
    responded_at TIMESTAMP WITH TIME ZONE, 
    id UUID NOT NULL, 
    tenant_id UUID NOT NULL, 
    CONSTRAINT pk_announcement_recipients PRIMARY KEY (id), 
    CONSTRAINT fk_announcement_recipients_announcement_id_announcements FOREIGN KEY(announcement_id) REFERENCES announcements (id) ON DELETE CASCADE, 
    CONSTRAINT fk_announcement_recipients_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE, 
    CONSTRAINT fk_announcement_recipients_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE, 
    CONSTRAINT uq_announcement_recipients_announcement_id_user_id UNIQUE (announcement_id, user_id)
);

CREATE INDEX ix_announcement_recipients_announcement_id ON announcement_recipients (announcement_id);

CREATE INDEX ix_announcement_recipients_inbox ON announcement_recipients (tenant_id, user_id, acknowledged_at);

CREATE INDEX ix_announcement_recipients_user_fk ON announcement_recipients (user_id);

CREATE INDEX ix_announcement_recipients_tenant_id ON announcement_recipients (tenant_id);

ALTER TABLE announcement_recipients ENABLE ROW LEVEL SECURITY;

ALTER TABLE announcement_recipients FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON announcement_recipients USING (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid))) WITH CHECK (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid)));

UPDATE smartged.alembic_version SET version_num='0041' WHERE smartged.alembic_version.version_num = '0040';

GRANT SELECT, INSERT, UPDATE, DELETE ON tenant_domains, identity_providers, user_identities, tenant_storage_profiles,
    tenant_identity_providers, user_module_licences, user_import_jobs, announcements, announcement_recipients TO smartged_app;
