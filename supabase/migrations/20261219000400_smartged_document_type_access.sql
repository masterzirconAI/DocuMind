SET search_path TO smartged, public, extensions;
ALTER TABLE roles ADD COLUMN document_type_scope JSONB;
UPDATE smartged.alembic_version SET version_num='0013' WHERE smartged.alembic_version.version_num = '0012';
