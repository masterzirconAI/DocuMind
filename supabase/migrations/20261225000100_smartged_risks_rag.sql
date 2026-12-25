

-- 0042 → 0043 : gestion des risques par métier, journal du moteur RAG (Supabase, schéma smartged) — appliquées le 25/12/2026
SET LOCAL search_path TO smartged, extensions, public;
SET LOCAL app.bypass_rls = 'on';

-- Running upgrade 0041 -> 0042

CREATE TABLE risks (
    reference VARCHAR(20) NOT NULL, 
    title VARCHAR(200) NOT NULL, 
    description TEXT, 
    template VARCHAR(40), 
    category VARCHAR(60) NOT NULL, 
    scenario_code VARCHAR(60), 
    source VARCHAR(20) NOT NULL, 
    probability INTEGER NOT NULL, 
    impact INTEGER NOT NULL, 
    score INTEGER NOT NULL, 
    level VARCHAR(20) NOT NULL, 
    residual_probability INTEGER, 
    residual_impact INTEGER, 
    exposure FLOAT, 
    evidence JSONB NOT NULL, 
    status VARCHAR(20) NOT NULL, 
    treatment TEXT, 
    owner_id UUID, 
    due_date DATE, 
    created_by UUID, 
    last_detected_at TIMESTAMP WITH TIME ZONE, 
    closed_at TIMESTAMP WITH TIME ZONE, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    tenant_id UUID NOT NULL, 
    CONSTRAINT pk_risks PRIMARY KEY (id), 
    CONSTRAINT fk_risks_created_by_users FOREIGN KEY(created_by) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT fk_risks_owner_id_users FOREIGN KEY(owner_id) REFERENCES users (id) ON DELETE SET NULL, 
    CONSTRAINT fk_risks_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE, 
    CONSTRAINT uq_risks_tenant_id_reference UNIQUE (tenant_id, reference), 
    CONSTRAINT uq_risks_tenant_id_scenario_code UNIQUE (tenant_id, scenario_code)
);

CREATE INDEX ix_risks_owner_fk ON risks (owner_id);

CREATE INDEX ix_risks_created_by_fk ON risks (created_by);

CREATE INDEX ix_risks_tenant_status ON risks (tenant_id, status, score);

CREATE INDEX ix_risks_tenant_id ON risks (tenant_id);

ALTER TABLE risks ENABLE ROW LEVEL SECURITY;

ALTER TABLE risks FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON risks USING (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid))) WITH CHECK (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid)));

CREATE TABLE risk_reviews (
    risk_id UUID NOT NULL, 
    user_id UUID, 
    action VARCHAR(30) NOT NULL, 
    from_score INTEGER, 
    to_score INTEGER, 
    note TEXT, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    id UUID NOT NULL, 
    tenant_id UUID NOT NULL, 
    CONSTRAINT pk_risk_reviews PRIMARY KEY (id), 
    CONSTRAINT fk_risk_reviews_risk_id_risks FOREIGN KEY(risk_id) REFERENCES risks (id) ON DELETE CASCADE, 
    CONSTRAINT fk_risk_reviews_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE, 
    CONSTRAINT fk_risk_reviews_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_risk_reviews_risk_id ON risk_reviews (risk_id);

CREATE INDEX ix_risk_reviews_user_fk ON risk_reviews (user_id);

CREATE INDEX ix_risk_reviews_tenant_id ON risk_reviews (tenant_id);

ALTER TABLE risk_reviews ENABLE ROW LEVEL SECURITY;

ALTER TABLE risk_reviews FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON risk_reviews USING (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid))) WITH CHECK (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid)));

CREATE TABLE risk_snapshots (
    day DATE NOT NULL, 
    open_count INTEGER NOT NULL, 
    critical_count INTEGER NOT NULL, 
    high_count INTEGER NOT NULL, 
    total_score INTEGER NOT NULL, 
    exposure FLOAT NOT NULL, 
    id UUID NOT NULL, 
    tenant_id UUID NOT NULL, 
    CONSTRAINT pk_risk_snapshots PRIMARY KEY (id), 
    CONSTRAINT fk_risk_snapshots_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE, 
    CONSTRAINT uq_risk_snapshots_tenant_id_day UNIQUE (tenant_id, day)
);

CREATE INDEX ix_risk_snapshots_tenant_id ON risk_snapshots (tenant_id);

ALTER TABLE risk_snapshots ENABLE ROW LEVEL SECURITY;

ALTER TABLE risk_snapshots FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON risk_snapshots USING (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid))) WITH CHECK (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid)));

UPDATE smartged.alembic_version SET version_num='0042' WHERE smartged.alembic_version.version_num = '0041';

-- Running upgrade 0042 -> 0043

CREATE TABLE rag_usage_logs (
    tenant_id UUID, 
    user_id UUID, 
    kind VARCHAR(20) NOT NULL, 
    provider VARCHAR(120) NOT NULL, 
    model VARCHAR(160), 
    status VARCHAR(20) NOT NULL, 
    input_tokens INTEGER NOT NULL, 
    output_tokens INTEGER NOT NULL, 
    latency_ms INTEGER, 
    cost FLOAT, 
    error VARCHAR(500), 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    id UUID NOT NULL, 
    CONSTRAINT pk_rag_usage_logs PRIMARY KEY (id), 
    CONSTRAINT fk_rag_usage_logs_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE, 
    CONSTRAINT fk_rag_usage_logs_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_rag_usage_logs_tenant_created ON rag_usage_logs (tenant_id, created_at);

CREATE INDEX ix_rag_usage_logs_kind_created ON rag_usage_logs (kind, created_at);

CREATE INDEX ix_rag_usage_logs_user_fk ON rag_usage_logs (user_id);

ALTER TABLE rag_usage_logs ENABLE ROW LEVEL SECURITY;

ALTER TABLE rag_usage_logs FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON rag_usage_logs USING (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid))) WITH CHECK (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid)));

UPDATE smartged.alembic_version SET version_num='0043' WHERE smartged.alembic_version.version_num = '0042';

GRANT SELECT, INSERT, UPDATE, DELETE ON risks, risk_reviews, risk_snapshots, rag_usage_logs TO smartged_app;
