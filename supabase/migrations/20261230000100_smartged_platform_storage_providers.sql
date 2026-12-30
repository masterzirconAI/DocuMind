-- 0048: platform storage beyond Cloudflare R2 (Amazon S3, Azure Blob, Azure Files): generic settings + encrypted secrets.
ALTER TABLE smartged.system_storage_config ADD COLUMN IF NOT EXISTS settings jsonb NOT NULL DEFAULT '{}'::jsonb;
ALTER TABLE smartged.system_storage_config ADD COLUMN IF NOT EXISTS secrets_encrypted text;
UPDATE smartged.alembic_version SET version_num = '0048' WHERE version_num = '0047';
