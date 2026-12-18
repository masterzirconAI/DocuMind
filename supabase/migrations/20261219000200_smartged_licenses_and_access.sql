SET search_path TO smartged, public, extensions;
ALTER TABLE users ADD COLUMN must_change_password BOOLEAN DEFAULT 'false' NOT NULL;

CREATE TABLE license_grants (
    id UUID NOT NULL, 
    tenant_id UUID NOT NULL, 
    metric VARCHAR(60) NOT NULL, 
    quantity BIGINT NOT NULL, 
    reason VARCHAR(500), 
    granted_by UUID, 
    expires_at TIMESTAMP WITH TIME ZONE, 
    revoked_at TIMESTAMP WITH TIME ZONE, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_license_grants PRIMARY KEY (id), 
    CONSTRAINT fk_license_grants_granted_by_users FOREIGN KEY(granted_by) REFERENCES users (id), 
    CONSTRAINT fk_license_grants_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE
);

CREATE INDEX ix_license_grants_granted_by_fk ON license_grants (granted_by);

CREATE INDEX ix_license_grants_tenant_id ON license_grants (tenant_id);

ALTER TABLE license_grants ENABLE ROW LEVEL SECURITY;

ALTER TABLE license_grants FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON license_grants USING (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid))) WITH CHECK (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid)));
UPDATE smartged.alembic_version SET version_num='0011' WHERE smartged.alembic_version.version_num = '0010';
GRANT SELECT, INSERT, UPDATE, DELETE ON smartged.license_grants TO smartged_app;
