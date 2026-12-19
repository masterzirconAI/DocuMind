SET LOCAL search_path TO smartged, extensions, public;
ALTER TABLE external_shares ADD COLUMN service_id UUID;
CREATE INDEX ix_external_shares_service_id ON external_shares (service_id);
ALTER TABLE external_shares ADD CONSTRAINT fk_external_shares_service_id_tenant_services FOREIGN KEY(service_id) REFERENCES tenant_services (id) ON DELETE CASCADE;
UPDATE smartged.alembic_version SET version_num='0032' WHERE smartged.alembic_version.version_num = '0031';
