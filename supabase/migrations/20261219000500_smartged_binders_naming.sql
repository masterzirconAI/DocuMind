SET search_path TO smartged, public, extensions;
ALTER TABLE document_types ADD COLUMN binder_rule JSONB;

ALTER TABLE document_types ADD COLUMN title_template VARCHAR(300);

ALTER TABLE documents ADD COLUMN binder VARCHAR(300);

ALTER TABLE documents ADD COLUMN title_auto BOOLEAN DEFAULT 'true' NOT NULL;

CREATE INDEX ix_documents_tenant_binder ON documents (tenant_id, binder);
UPDATE smartged.alembic_version SET version_num='0014' WHERE smartged.alembic_version.version_num = '0013';
