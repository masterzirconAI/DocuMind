SET LOCAL search_path TO smartged, extensions, public;
SET LOCAL app.bypass_rls = 'on';
CREATE TABLE tenant_services (
    code VARCHAR(60) NOT NULL, 
    name VARCHAR(160) NOT NULL, 
    description VARCHAR(1000), 
    is_active BOOLEAN DEFAULT true NOT NULL, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    tenant_id UUID NOT NULL, 
    CONSTRAINT pk_tenant_services PRIMARY KEY (id), 
    CONSTRAINT fk_tenant_services_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE, 
    CONSTRAINT uq_tenant_services_tenant_code UNIQUE (tenant_id, code), 
    CONSTRAINT uq_tenant_services_tenant_id_id UNIQUE (tenant_id, id)
);
CREATE INDEX ix_tenant_services_tenant_id ON tenant_services (tenant_id);
CREATE INDEX ix_tenant_services_tenant_active ON tenant_services (tenant_id, is_active);
CREATE TABLE tenant_service_members (
    service_id UUID NOT NULL, 
    user_id UUID NOT NULL, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    tenant_id UUID NOT NULL, 
    CONSTRAINT pk_tenant_service_members PRIMARY KEY (id), 
    CONSTRAINT fk_tenant_service_members_tenant_id_tenant_services FOREIGN KEY(tenant_id, service_id) REFERENCES tenant_services (tenant_id, id) ON DELETE CASCADE, 
    CONSTRAINT fk_tenant_service_members_tenant_id_user_tenants FOREIGN KEY(tenant_id, user_id) REFERENCES user_tenants (tenant_id, user_id) ON DELETE CASCADE, 
    CONSTRAINT fk_tenant_service_members_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE, 
    CONSTRAINT uq_tenant_service_members_assignment UNIQUE (tenant_id, service_id, user_id)
);
CREATE INDEX ix_tenant_service_members_tenant_id ON tenant_service_members (tenant_id);
CREATE INDEX ix_tenant_service_members_user ON tenant_service_members (tenant_id, user_id);
INSERT INTO permissions (id, code, resource, action) SELECT gen_random_uuid(), 'service:' || 'create', 'service', 'create' WHERE NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'service:' || 'create');
INSERT INTO permissions (id, code, resource, action) SELECT gen_random_uuid(), 'service:' || 'read', 'service', 'read' WHERE NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'service:' || 'read');
INSERT INTO permissions (id, code, resource, action) SELECT gen_random_uuid(), 'service:' || 'update', 'service', 'update' WHERE NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'service:' || 'update');
INSERT INTO permissions (id, code, resource, action) SELECT gen_random_uuid(), 'service:' || 'delete', 'service', 'delete' WHERE NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'service:' || 'delete');
INSERT INTO permissions (id, code, resource, action) SELECT gen_random_uuid(), 'service:' || 'manage_members', 'service', 'manage_members' WHERE NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'service:' || 'manage_members');
INSERT INTO role_permissions (id, tenant_id, role_id, permission_code)
        SELECT gen_random_uuid(), r.tenant_id, r.id, p.code
        FROM roles r
        JOIN permissions p ON p.code LIKE 'service:%'
        WHERE r.code = 'tenant_admin'
          AND NOT EXISTS (
              SELECT 1 FROM role_permissions rp
              WHERE rp.tenant_id = r.tenant_id
                AND rp.role_id = r.id
                AND rp.permission_code = p.code
          );
ALTER TABLE tenant_services ENABLE ROW LEVEL SECURITY;
ALTER TABLE tenant_services FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON tenant_services USING (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid))) WITH CHECK (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid)));
ALTER TABLE tenant_service_members ENABLE ROW LEVEL SECURITY;
ALTER TABLE tenant_service_members FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON tenant_service_members USING (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid))) WITH CHECK (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid)));
UPDATE smartged.alembic_version SET version_num='0024' WHERE smartged.alembic_version.version_num = '0023';
CREATE TYPE socle_installation_status AS ENUM ('pending', 'planning', 'applying', 'completed', 'completed_with_warnings', 'failed', 'rolling_back', 'rolled_back');
CREATE TABLE socle_installations (
    service_id UUID NOT NULL, 
    socle_code VARCHAR(100) NOT NULL, 
    catalog_version VARCHAR(40) NOT NULL, 
    status socle_installation_status DEFAULT 'pending' NOT NULL, 
    manifest_hash VARCHAR(64) NOT NULL, 
    configuration JSONB DEFAULT '{}'::jsonb NOT NULL, 
    overrides JSONB DEFAULT '{}'::jsonb NOT NULL, 
    last_error TEXT, 
    started_at TIMESTAMP WITH TIME ZONE, 
    completed_at TIMESTAMP WITH TIME ZONE, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    tenant_id UUID NOT NULL, 
    CONSTRAINT pk_socle_installations PRIMARY KEY (id), 
    CONSTRAINT fk_socle_installations_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE, 
    CONSTRAINT fk_socle_installations_tenant_id_tenant_services FOREIGN KEY(tenant_id, service_id) REFERENCES tenant_services (tenant_id, id) ON DELETE CASCADE, 
    CONSTRAINT uq_socle_installations_scope_code UNIQUE (tenant_id, service_id, socle_code), 
    CONSTRAINT uq_socle_installations_tenant_id_id UNIQUE (tenant_id, id)
);
CREATE INDEX ix_socle_installations_tenant_id ON socle_installations (tenant_id);
CREATE INDEX ix_socle_installations_tenant_status ON socle_installations (tenant_id, status);
ALTER TABLE socle_installations ENABLE ROW LEVEL SECURITY;
ALTER TABLE socle_installations FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON socle_installations USING (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid))) WITH CHECK (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid)));
CREATE TABLE socle_installation_items (
    installation_id UUID NOT NULL, 
    resource_key VARCHAR(200) NOT NULL, 
    resource_kind VARCHAR(60) NOT NULL, 
    target_id UUID, 
    action VARCHAR(30) NOT NULL, 
    source_hash VARCHAR(64) NOT NULL, 
    status VARCHAR(30) DEFAULT 'pending' NOT NULL, 
    details JSONB DEFAULT '{}'::jsonb NOT NULL, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    tenant_id UUID NOT NULL, 
    CONSTRAINT pk_socle_installation_items PRIMARY KEY (id), 
    CONSTRAINT fk_socle_installation_items_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE, 
    CONSTRAINT fk_socle_installation_items_tenant_id_socle_installations FOREIGN KEY(tenant_id, installation_id) REFERENCES socle_installations (tenant_id, id) ON DELETE CASCADE, 
    CONSTRAINT uq_socle_installation_items_resource UNIQUE (tenant_id, installation_id, resource_key)
);
CREATE INDEX ix_socle_installation_items_tenant_id ON socle_installation_items (tenant_id);
CREATE INDEX ix_socle_installation_items_installation ON socle_installation_items (tenant_id, installation_id);
ALTER TABLE socle_installation_items ENABLE ROW LEVEL SECURITY;
ALTER TABLE socle_installation_items FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON socle_installation_items USING (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid))) WITH CHECK (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid)));
ALTER TABLE documents ADD CONSTRAINT uq_documents_tenant_id_id UNIQUE (tenant_id, id);
CREATE TABLE document_certifications (
    document_id UUID NOT NULL, 
    version_number INTEGER NOT NULL, 
    verification_id VARCHAR(80) NOT NULL, 
    document_sha256 VARCHAR(64) NOT NULL, 
    metadata_sha256 VARCHAR(64) NOT NULL, 
    signature_algorithm VARCHAR(40) NOT NULL, 
    key_reference VARCHAR(500) NOT NULL, 
    signature TEXT NOT NULL, 
    status VARCHAR(30) DEFAULT 'authentic' NOT NULL, 
    visible_metadata JSONB DEFAULT '{}'::jsonb NOT NULL, 
    issued_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    revoked_at TIMESTAMP WITH TIME ZONE, 
    revoked_reason TEXT, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    tenant_id UUID NOT NULL, 
    CONSTRAINT pk_document_certifications PRIMARY KEY (id), 
    CONSTRAINT fk_document_certifications_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE, 
    CONSTRAINT fk_document_certifications_tenant_id_documents FOREIGN KEY(tenant_id, document_id) REFERENCES documents (tenant_id, id) ON DELETE RESTRICT, 
    CONSTRAINT uq_document_certifications_verification_id UNIQUE (verification_id)
);
CREATE INDEX ix_document_certifications_tenant_id ON document_certifications (tenant_id);
CREATE INDEX ix_document_certifications_document_version ON document_certifications (tenant_id, document_id, version_number);
CREATE INDEX ix_document_certifications_status ON document_certifications (tenant_id, status);
ALTER TABLE document_certifications ENABLE ROW LEVEL SECURITY;
ALTER TABLE document_certifications FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON document_certifications USING (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid))) WITH CHECK (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid)));
UPDATE smartged.alembic_version SET version_num='0025' WHERE smartged.alembic_version.version_num = '0024';
ALTER TABLE folders ADD COLUMN service_id UUID;
ALTER TABLE documents ADD COLUMN service_id UUID;
ALTER TABLE folders ADD CONSTRAINT fk_folders_tenant_service FOREIGN KEY(tenant_id, service_id) REFERENCES tenant_services (tenant_id, id) ON DELETE RESTRICT;
ALTER TABLE documents ADD CONSTRAINT fk_documents_tenant_service FOREIGN KEY(tenant_id, service_id) REFERENCES tenant_services (tenant_id, id) ON DELETE RESTRICT;
CREATE INDEX ix_folders_service_id ON folders (service_id);
CREATE INDEX ix_documents_service_id ON documents (service_id);
UPDATE smartged.alembic_version SET version_num='0026' WHERE smartged.alembic_version.version_num = '0025';
ALTER TABLE document_types ADD COLUMN service_id UUID;
ALTER TABLE document_types ADD CONSTRAINT fk_document_types_tenant_service FOREIGN KEY(tenant_id, service_id) REFERENCES tenant_services (tenant_id, id) ON DELETE RESTRICT;
CREATE INDEX ix_document_types_service_id ON document_types (service_id);
ALTER TABLE object_types ADD COLUMN service_id UUID;
ALTER TABLE object_types ADD CONSTRAINT fk_object_types_tenant_service FOREIGN KEY(tenant_id, service_id) REFERENCES tenant_services (tenant_id, id) ON DELETE RESTRICT;
CREATE INDEX ix_object_types_service_id ON object_types (service_id);
ALTER TABLE business_objects ADD COLUMN service_id UUID;
ALTER TABLE business_objects ADD CONSTRAINT fk_business_objects_tenant_service FOREIGN KEY(tenant_id, service_id) REFERENCES tenant_services (tenant_id, id) ON DELETE RESTRICT;
CREATE INDEX ix_business_objects_service_id ON business_objects (service_id);
ALTER TABLE workflow_definitions ADD COLUMN service_id UUID;
ALTER TABLE workflow_definitions ADD CONSTRAINT fk_workflow_definitions_tenant_service FOREIGN KEY(tenant_id, service_id) REFERENCES tenant_services (tenant_id, id) ON DELETE RESTRICT;
CREATE INDEX ix_workflow_definitions_service_id ON workflow_definitions (service_id);
UPDATE smartged.alembic_version SET version_num='0027' WHERE smartged.alembic_version.version_num = '0026';
ALTER TABLE document_certifications ADD COLUMN certified_storage_path VARCHAR(1000);
ALTER TABLE document_certifications ADD COLUMN certified_sha256 VARCHAR(64);
UPDATE smartged.alembic_version SET version_num='0028' WHERE smartged.alembic_version.version_num = '0027';
INSERT INTO permissions (id, code, resource, action) SELECT gen_random_uuid(), 'document:certify', 'document', 'certify' WHERE NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'document:certify');
INSERT INTO role_permissions (id, tenant_id, role_id, permission_code)
        SELECT gen_random_uuid(), r.tenant_id, r.id, 'document:certify'
        FROM roles r
        WHERE r.code = 'tenant_admin'
          AND NOT EXISTS (
              SELECT 1 FROM role_permissions rp
              WHERE rp.tenant_id = r.tenant_id
                AND rp.role_id = r.id
                AND rp.permission_code = 'document:certify'
          );
UPDATE smartged.alembic_version SET version_num='0029' WHERE smartged.alembic_version.version_num = '0028';
CREATE TABLE service_resource_shares (
    service_id UUID NOT NULL, 
    resource_kind VARCHAR(40) NOT NULL, 
    resource_id UUID NOT NULL, 
    created_by UUID, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    tenant_id UUID NOT NULL, 
    CONSTRAINT pk_service_resource_shares PRIMARY KEY (id), 
    CONSTRAINT fk_service_resource_shares_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE, 
    CONSTRAINT fk_service_resource_shares_tenant_id_tenant_services FOREIGN KEY(tenant_id, service_id) REFERENCES tenant_services (tenant_id, id) ON DELETE CASCADE, 
    CONSTRAINT uq_service_resource_shares_target_resource UNIQUE (tenant_id, service_id, resource_kind, resource_id), 
    CONSTRAINT ck_service_resource_shares_ck_service_resource_shares_kind CHECK (resource_kind IN ('document_type', 'object_type', 'business_object'))
);
CREATE INDEX ix_service_resource_shares_tenant_id ON service_resource_shares (tenant_id);
CREATE INDEX ix_service_resource_shares_resource ON service_resource_shares (tenant_id, resource_kind, resource_id);
ALTER TABLE service_resource_shares ENABLE ROW LEVEL SECURITY;
ALTER TABLE service_resource_shares FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON service_resource_shares USING (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid))) WITH CHECK (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid)));
UPDATE smartged.alembic_version SET version_num='0030' WHERE smartged.alembic_version.version_num = '0029';
ALTER TABLE event_rules ADD COLUMN service_id UUID;
ALTER TABLE event_rules ADD CONSTRAINT fk_event_rules_tenant_service FOREIGN KEY(tenant_id, service_id) REFERENCES tenant_services (tenant_id, id) ON DELETE RESTRICT;
CREATE INDEX ix_event_rules_service_id ON event_rules (service_id);
UPDATE smartged.alembic_version SET version_num='0031' WHERE smartged.alembic_version.version_num = '0030';
GRANT SELECT, INSERT, UPDATE, DELETE ON smartged.tenant_services, smartged.tenant_service_members, smartged.socle_installations, smartged.socle_installation_items, smartged.document_certifications, smartged.service_resource_shares TO smartged_app;
