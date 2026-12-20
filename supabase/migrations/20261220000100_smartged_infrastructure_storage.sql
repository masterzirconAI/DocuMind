-- 0034 Infrastructure & stockage (Supabase, schéma smartged) — NON APPLIQUÉE : en attente d'accord pour la production
SET LOCAL search_path TO smartged, extensions, public;
SET LOCAL app.bypass_rls = 'on';

-- Running upgrade 0033 -> 0034

CREATE TABLE storage_health_checks (
    kind VARCHAR(20) NOT NULL, 
    provider VARCHAR(30) NOT NULL, 
    status VARCHAR(30) NOT NULL, 
    latency_ms INTEGER, 
    detail VARCHAR(500), 
    data JSONB NOT NULL, 
    checked_by UUID, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    id UUID NOT NULL, 
    CONSTRAINT pk_storage_health_checks PRIMARY KEY (id), 
    CONSTRAINT fk_storage_health_checks_checked_by_users FOREIGN KEY(checked_by) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_storage_health_checks_checked_by_fk ON storage_health_checks (checked_by);

CREATE INDEX ix_storage_health_checks_kind_created ON storage_health_checks (kind, created_at);

CREATE TABLE system_storage_config (
    provider VARCHAR(30) NOT NULL, 
    account_id VARCHAR(64), 
    endpoint_url VARCHAR(300), 
    bucket VARCHAR(63) NOT NULL, 
    region VARCHAR(40) NOT NULL, 
    protocol VARCHAR(10) NOT NULL, 
    storage_mode VARCHAR(20) NOT NULL, 
    access_key_id_encrypted TEXT, 
    secret_access_key_encrypted TEXT, 
    access_key_hint VARCHAR(10), 
    enabled BOOLEAN NOT NULL, 
    last_test_status VARCHAR(30), 
    last_test_at TIMESTAMP WITH TIME ZONE, 
    last_test_latency_ms INTEGER, 
    last_test_detail VARCHAR(500), 
    last_test_write_ok BOOLEAN, 
    config_fingerprint VARCHAR(64), 
    updated_by UUID, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_system_storage_config PRIMARY KEY (id), 
    CONSTRAINT fk_system_storage_config_updated_by_users FOREIGN KEY(updated_by) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT uq_system_storage_config_provider UNIQUE (provider)
);

CREATE TABLE storage_operations (
    operation VARCHAR(30) NOT NULL, 
    provider VARCHAR(30) NOT NULL, 
    document_id UUID, 
    version_number INTEGER, 
    storage_key VARCHAR(1000) NOT NULL, 
    sha256 VARCHAR(64), 
    size INTEGER, 
    status VARCHAR(20) NOT NULL, 
    error VARCHAR(500), 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    finished_at TIMESTAMP WITH TIME ZONE, 
    id UUID NOT NULL, 
    tenant_id UUID NOT NULL, 
    CONSTRAINT pk_storage_operations PRIMARY KEY (id), 
    CONSTRAINT fk_storage_operations_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE
);

CREATE INDEX ix_storage_operations_status ON storage_operations (status);

CREATE INDEX ix_storage_operations_tenant_created ON storage_operations (tenant_id, created_at);

CREATE INDEX ix_storage_operations_tenant_id ON storage_operations (tenant_id);

ALTER TABLE document_versions ADD COLUMN status VARCHAR(20) DEFAULT 'available' NOT NULL;

ALTER TABLE storage_operations ENABLE ROW LEVEL SECURITY;

ALTER TABLE storage_operations FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON storage_operations USING (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid))) WITH CHECK (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid)));

UPDATE alembic_version SET version_num='0034' WHERE alembic_version.version_num = '0033';

GRANT SELECT, INSERT, UPDATE, DELETE ON system_storage_config, storage_health_checks, storage_operations TO smartged_app;
