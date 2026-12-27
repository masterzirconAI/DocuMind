-- 0046 : demandes de signature envoyées par un fournisseur externe (DocuSign) (Supabase, schéma smartged) — appliquée le 27/12/2026
SET LOCAL search_path TO smartged, extensions, public;
ALTER TABLE signature_requests ADD COLUMN provider VARCHAR(20) DEFAULT 'native' NOT NULL;
ALTER TABLE signature_requests ADD COLUMN provider_ref VARCHAR(120);
ALTER TABLE signature_requests ADD COLUMN provider_status VARCHAR(40);
UPDATE smartged.alembic_version SET version_num='0046' WHERE smartged.alembic_version.version_num = '0045';
