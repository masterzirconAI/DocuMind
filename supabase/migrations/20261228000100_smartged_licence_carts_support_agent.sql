-- 0047 : paniers de licences et agent support intelligent (Supabase, schéma smartged) — appliquée le 28/12/2026
SET LOCAL search_path TO smartged, extensions, public;
ALTER TABLE licence_requests ADD COLUMN cart_id UUID;
CREATE INDEX ix_licence_requests_cart ON licence_requests (tenant_id, cart_id);
ALTER TABLE support_tickets ADD COLUMN handled_by VARCHAR(10) DEFAULT 'human' NOT NULL;
ALTER TABLE support_tickets ADD COLUMN escalated_at TIMESTAMP WITH TIME ZONE;
ALTER TABLE support_tickets ADD COLUMN agent_turns INTEGER DEFAULT '0' NOT NULL;
ALTER TABLE support_messages ALTER COLUMN author_id DROP NOT NULL;
ALTER TABLE support_messages ADD COLUMN author_kind VARCHAR(10) DEFAULT 'user' NOT NULL;
ALTER TABLE support_messages ADD COLUMN extra JSONB;
UPDATE smartged.alembic_version SET version_num='0047' WHERE smartged.alembic_version.version_num = '0046';
