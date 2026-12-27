-- 0047 : application mobile, téléphones associés et connexions validées depuis un téléphone (Supabase, schéma smartged) — À APPLIQUER
SET LOCAL search_path TO smartged, extensions, public;
CREATE TABLE mobile_devices (
    user_id UUID NOT NULL, 
    name VARCHAR(120) NOT NULL, 
    platform VARCHAR(20) NOT NULL, 
    secret_hash VARCHAR(64) NOT NULL, 
    push_token VARCHAR(200), 
    last_seen_at TIMESTAMP WITH TIME ZONE, 
    revoked_at TIMESTAMP WITH TIME ZONE, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_mobile_devices PRIMARY KEY (id), 
    CONSTRAINT fk_mobile_devices_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE, 
    CONSTRAINT uq_mobile_devices_secret_hash UNIQUE (secret_hash)
);
CREATE INDEX ix_mobile_devices_user_id ON mobile_devices (user_id);
CREATE TABLE login_challenges (
    user_id UUID NOT NULL, 
    tenant_id UUID, 
    kind VARCHAR(10) NOT NULL, 
    via VARCHAR(20) NOT NULL, 
    token_hash VARCHAR(64) NOT NULL, 
    number INTEGER NOT NULL, 
    status VARCHAR(10) NOT NULL, 
    device_name VARCHAR(120), 
    ip_address VARCHAR(64), 
    user_agent VARCHAR(400), 
    expires_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    decided_at TIMESTAMP WITH TIME ZONE, 
    decided_by UUID, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_login_challenges PRIMARY KEY (id), 
    CONSTRAINT fk_login_challenges_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE, 
    CONSTRAINT fk_login_challenges_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE, 
    CONSTRAINT fk_login_challenges_decided_by_mobile_devices FOREIGN KEY(decided_by) REFERENCES mobile_devices (id) ON DELETE SET NULL, 
    CONSTRAINT uq_login_challenges_token_hash UNIQUE (token_hash)
);
CREATE INDEX ix_login_challenges_user_id ON login_challenges (user_id);
CREATE INDEX ix_login_challenges_tenant_id ON login_challenges (tenant_id);
CREATE INDEX ix_login_challenges_decided_by ON login_challenges (decided_by);
ALTER TABLE user_sessions ADD COLUMN device_id UUID;
ALTER TABLE user_sessions ADD CONSTRAINT fk_user_sessions_device_id_mobile_devices FOREIGN KEY(device_id) REFERENCES mobile_devices (id) ON DELETE CASCADE;
CREATE INDEX ix_user_sessions_device_id ON user_sessions (device_id);
UPDATE smartged.alembic_version SET version_num='0047' WHERE smartged.alembic_version.version_num = '0046';
