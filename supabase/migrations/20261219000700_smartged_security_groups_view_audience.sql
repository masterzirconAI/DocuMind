SET search_path TO smartged, public, extensions;
ALTER TABLE groups ADD COLUMN document_type_scope JSONB;

ALTER TABLE document_views ADD COLUMN audience JSONB;
UPDATE smartged.alembic_version SET version_num='0016' WHERE smartged.alembic_version.version_num = '0015';
