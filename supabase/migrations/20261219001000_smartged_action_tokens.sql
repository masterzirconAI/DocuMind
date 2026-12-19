BEGIN;

CREATE SCHEMA IF NOT EXISTS smartged;

SET search_path TO smartged, public, extensions;

-- Running upgrade 0019 -> 0020

CREATE TABLE action_tokens (
    user_id UUID NOT NULL, 
    tenant_id UUID, 
    purpose VARCHAR(20) NOT NULL, 
    token_hash VARCHAR(64) NOT NULL, 
    expires_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    used_at TIMESTAMP WITH TIME ZONE, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_action_tokens PRIMARY KEY (id), 
    CONSTRAINT fk_action_tokens_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE, 
    CONSTRAINT fk_action_tokens_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE, 
    CONSTRAINT uq_action_tokens_token_hash UNIQUE (token_hash)
);

CREATE INDEX ix_action_tokens_user_id ON action_tokens (user_id);

CREATE INDEX ix_action_tokens_tenant_id ON action_tokens (tenant_id);

UPDATE smartged.alembic_version SET version_num='0020' WHERE smartged.alembic_version.version_num = '0019';

COMMIT;

