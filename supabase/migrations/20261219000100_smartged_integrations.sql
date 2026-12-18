SET search_path TO smartged, public, extensions;
CREATE TABLE api_keys (
    name VARCHAR(120) NOT NULL, 
    prefix VARCHAR(16) NOT NULL, 
    key_hash VARCHAR(64) NOT NULL, 
    scopes JSONB NOT NULL, 
    created_by UUID NOT NULL, 
    expires_at TIMESTAMP WITH TIME ZONE, 
    revoked_at TIMESTAMP WITH TIME ZONE, 
    last_used_at TIMESTAMP WITH TIME ZONE, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    tenant_id UUID NOT NULL, 
    CONSTRAINT pk_api_keys PRIMARY KEY (id), 
    CONSTRAINT fk_api_keys_created_by_users FOREIGN KEY(created_by) REFERENCES users (id), 
    CONSTRAINT fk_api_keys_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE
);

CREATE INDEX ix_api_keys_created_by_fk ON api_keys (created_by);

CREATE INDEX ix_api_keys_tenant_id ON api_keys (tenant_id);

CREATE UNIQUE INDEX uq_api_keys_key_hash ON api_keys (key_hash);

CREATE TABLE webhook_endpoints (
    url VARCHAR(1000) NOT NULL, 
    description VARCHAR(300), 
    events JSONB NOT NULL, 
    secret_encrypted TEXT NOT NULL, 
    is_active BOOLEAN NOT NULL, 
    created_by UUID, 
    last_status VARCHAR(20), 
    last_delivery_at TIMESTAMP WITH TIME ZONE, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    tenant_id UUID NOT NULL, 
    CONSTRAINT pk_webhook_endpoints PRIMARY KEY (id), 
    CONSTRAINT fk_webhook_endpoints_created_by_users FOREIGN KEY(created_by) REFERENCES users (id), 
    CONSTRAINT fk_webhook_endpoints_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE
);

CREATE INDEX ix_webhook_endpoints_created_by_fk ON webhook_endpoints (created_by);

CREATE INDEX ix_webhook_endpoints_tenant_id ON webhook_endpoints (tenant_id);

CREATE TABLE connectors (
    name VARCHAR(120) NOT NULL, 
    kind VARCHAR(30) NOT NULL, 
    config JSONB NOT NULL, 
    secrets_encrypted TEXT, 
    target_folder_id UUID, 
    document_type_id UUID, 
    tags JSONB NOT NULL, 
    poll_minutes INTEGER NOT NULL, 
    is_active BOOLEAN NOT NULL, 
    created_by UUID NOT NULL, 
    last_run_at TIMESTAMP WITH TIME ZONE, 
    last_status VARCHAR(20), 
    last_error VARCHAR(1000), 
    last_imported INTEGER NOT NULL, 
    total_imported INTEGER NOT NULL, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    tenant_id UUID NOT NULL, 
    CONSTRAINT pk_connectors PRIMARY KEY (id), 
    CONSTRAINT fk_connectors_created_by_users FOREIGN KEY(created_by) REFERENCES users (id), 
    CONSTRAINT fk_connectors_document_type_id_document_types FOREIGN KEY(document_type_id) REFERENCES document_types (id) ON DELETE SET NULL, 
    CONSTRAINT fk_connectors_target_folder_id_folders FOREIGN KEY(target_folder_id) REFERENCES folders (id) ON DELETE SET NULL, 
    CONSTRAINT fk_connectors_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE
);

CREATE INDEX ix_connectors_created_by_fk ON connectors (created_by);

CREATE INDEX ix_connectors_document_type_id_fk ON connectors (document_type_id);

CREATE INDEX ix_connectors_target_folder_id_fk ON connectors (target_folder_id);

CREATE INDEX ix_connectors_tenant_id ON connectors (tenant_id);

CREATE TABLE webhook_deliveries (
    endpoint_id UUID NOT NULL, 
    event VARCHAR(60) NOT NULL, 
    payload JSONB NOT NULL, 
    status VARCHAR(20) NOT NULL, 
    attempts INTEGER NOT NULL, 
    response_status INTEGER, 
    response_body VARCHAR(1000), 
    error VARCHAR(1000), 
    next_attempt_at TIMESTAMP WITH TIME ZONE, 
    delivered_at TIMESTAMP WITH TIME ZONE, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    id UUID NOT NULL, 
    tenant_id UUID NOT NULL, 
    CONSTRAINT pk_webhook_deliveries PRIMARY KEY (id), 
    CONSTRAINT fk_webhook_deliveries_endpoint_id_webhook_endpoints FOREIGN KEY(endpoint_id) REFERENCES webhook_endpoints (id) ON DELETE CASCADE, 
    CONSTRAINT fk_webhook_deliveries_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE
);

CREATE INDEX ix_webhook_deliveries_endpoint ON webhook_deliveries (endpoint_id, created_at);

CREATE INDEX ix_webhook_deliveries_tenant_id ON webhook_deliveries (tenant_id);

CREATE TABLE connector_items (
    connector_id UUID NOT NULL, 
    external_id VARCHAR(500) NOT NULL, 
    name VARCHAR(500), 
    document_id UUID, 
    status VARCHAR(20) NOT NULL, 
    detail VARCHAR(500), 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    id UUID NOT NULL, 
    tenant_id UUID NOT NULL, 
    CONSTRAINT pk_connector_items PRIMARY KEY (id), 
    CONSTRAINT fk_connector_items_connector_id_connectors FOREIGN KEY(connector_id) REFERENCES connectors (id) ON DELETE CASCADE, 
    CONSTRAINT fk_connector_items_document_id_documents FOREIGN KEY(document_id) REFERENCES documents (id) ON DELETE SET NULL, 
    CONSTRAINT fk_connector_items_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE
);

CREATE INDEX ix_connector_items_document_id_fk ON connector_items (document_id);

CREATE INDEX ix_connector_items_tenant_id ON connector_items (tenant_id);

CREATE UNIQUE INDEX uq_connector_items_external ON connector_items (connector_id, external_id);

ALTER TABLE api_keys ENABLE ROW LEVEL SECURITY;

ALTER TABLE api_keys FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON api_keys USING (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid))) WITH CHECK (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid)));

ALTER TABLE webhook_endpoints ENABLE ROW LEVEL SECURITY;

ALTER TABLE webhook_endpoints FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON webhook_endpoints USING (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid))) WITH CHECK (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid)));

ALTER TABLE webhook_deliveries ENABLE ROW LEVEL SECURITY;

ALTER TABLE webhook_deliveries FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON webhook_deliveries USING (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid))) WITH CHECK (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid)));

ALTER TABLE connectors ENABLE ROW LEVEL SECURITY;

ALTER TABLE connectors FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON connectors USING (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid))) WITH CHECK (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid)));

ALTER TABLE connector_items ENABLE ROW LEVEL SECURITY;

ALTER TABLE connector_items FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON connector_items USING (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid))) WITH CHECK (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid)));
UPDATE smartged.alembic_version SET version_num='0010' WHERE smartged.alembic_version.version_num = '0009';
GRANT SELECT, INSERT, UPDATE, DELETE ON smartged.api_keys, smartged.webhook_endpoints, smartged.connectors, smartged.webhook_deliveries, smartged.connector_items TO smartged_app;
