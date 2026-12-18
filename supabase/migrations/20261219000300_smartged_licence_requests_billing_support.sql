SET search_path TO smartged, public, extensions;
CREATE TABLE module_prices (
    module VARCHAR(60) NOT NULL, 
    billing_mode VARCHAR(20) NOT NULL, 
    unit_price_cents BIGINT NOT NULL, 
    currency VARCHAR(3) NOT NULL, 
    is_active BOOLEAN NOT NULL, 
    description VARCHAR(500), 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_module_prices PRIMARY KEY (id)
);

CREATE UNIQUE INDEX uq_module_prices_module ON module_prices (module);

CREATE TABLE licence_requests (
    requested_by UUID NOT NULL, 
    module VARCHAR(60) NOT NULL, 
    quantity INTEGER NOT NULL, 
    billing_mode VARCHAR(20) NOT NULL, 
    unit_price_cents BIGINT NOT NULL, 
    annual_amount_cents BIGINT NOT NULL, 
    currency VARCHAR(3) NOT NULL, 
    comment TEXT, 
    status VARCHAR(20) NOT NULL, 
    admin_decided_by UUID, 
    admin_decided_at TIMESTAMP WITH TIME ZONE, 
    admin_comment TEXT, 
    pilot_decided_by UUID, 
    pilot_decided_at TIMESTAMP WITH TIME ZONE, 
    pilot_comment TEXT, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    tenant_id UUID NOT NULL, 
    CONSTRAINT pk_licence_requests PRIMARY KEY (id), 
    CONSTRAINT fk_licence_requests_admin_decided_by_users FOREIGN KEY(admin_decided_by) REFERENCES users (id), 
    CONSTRAINT fk_licence_requests_pilot_decided_by_users FOREIGN KEY(pilot_decided_by) REFERENCES users (id), 
    CONSTRAINT fk_licence_requests_requested_by_users FOREIGN KEY(requested_by) REFERENCES users (id), 
    CONSTRAINT fk_licence_requests_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE
);

CREATE INDEX ix_licence_requests_admin_by_fk ON licence_requests (admin_decided_by);

CREATE INDEX ix_licence_requests_pilot_by_fk ON licence_requests (pilot_decided_by);

CREATE INDEX ix_licence_requests_requested_by_fk ON licence_requests (requested_by);

CREATE INDEX ix_licence_requests_status ON licence_requests (tenant_id, status);

CREATE INDEX ix_licence_requests_tenant_id ON licence_requests (tenant_id);

CREATE TABLE support_tickets (
    number INTEGER NOT NULL, 
    created_by UUID NOT NULL, 
    module VARCHAR(60) NOT NULL, 
    title VARCHAR(200) NOT NULL, 
    description TEXT NOT NULL, 
    context JSONB NOT NULL, 
    priority VARCHAR(10) NOT NULL, 
    status VARCHAR(20) NOT NULL, 
    assigned_to UUID, 
    closed_at TIMESTAMP WITH TIME ZONE, 
    id UUID NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    tenant_id UUID NOT NULL, 
    CONSTRAINT pk_support_tickets PRIMARY KEY (id), 
    CONSTRAINT fk_support_tickets_assigned_to_users FOREIGN KEY(assigned_to) REFERENCES users (id), 
    CONSTRAINT fk_support_tickets_created_by_users FOREIGN KEY(created_by) REFERENCES users (id), 
    CONSTRAINT fk_support_tickets_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE
);

CREATE INDEX ix_support_tickets_assigned_to_fk ON support_tickets (assigned_to);

CREATE INDEX ix_support_tickets_created_by_fk ON support_tickets (created_by);

CREATE INDEX ix_support_tickets_status ON support_tickets (status, updated_at);

CREATE INDEX ix_support_tickets_tenant_id ON support_tickets (tenant_id);

CREATE UNIQUE INDEX uq_support_tickets_number ON support_tickets (tenant_id, number);

CREATE TABLE billing_entries (
    request_id UUID, 
    module VARCHAR(60) NOT NULL, 
    description VARCHAR(300) NOT NULL, 
    quantity INTEGER NOT NULL, 
    unit_price_cents BIGINT NOT NULL, 
    amount_cents BIGINT NOT NULL, 
    currency VARCHAR(3) NOT NULL, 
    period_start DATE NOT NULL, 
    period_end DATE NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    id UUID NOT NULL, 
    tenant_id UUID NOT NULL, 
    CONSTRAINT pk_billing_entries PRIMARY KEY (id), 
    CONSTRAINT fk_billing_entries_request_id_licence_requests FOREIGN KEY(request_id) REFERENCES licence_requests (id) ON DELETE SET NULL, 
    CONSTRAINT fk_billing_entries_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE
);

CREATE INDEX ix_billing_entries_request_id_fk ON billing_entries (request_id);

CREATE INDEX ix_billing_entries_tenant_id ON billing_entries (tenant_id);

CREATE TABLE support_messages (
    ticket_id UUID NOT NULL, 
    author_id UUID NOT NULL, 
    from_support BOOLEAN NOT NULL, 
    body TEXT NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    id UUID NOT NULL, 
    tenant_id UUID NOT NULL, 
    CONSTRAINT pk_support_messages PRIMARY KEY (id), 
    CONSTRAINT fk_support_messages_author_id_users FOREIGN KEY(author_id) REFERENCES users (id), 
    CONSTRAINT fk_support_messages_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE, 
    CONSTRAINT fk_support_messages_ticket_id_support_tickets FOREIGN KEY(ticket_id) REFERENCES support_tickets (id) ON DELETE CASCADE
);

CREATE INDEX ix_support_messages_author_id_fk ON support_messages (author_id);

CREATE INDEX ix_support_messages_tenant_id ON support_messages (tenant_id);

CREATE INDEX ix_support_messages_ticket ON support_messages (ticket_id, created_at);

ALTER TABLE document_types ADD COLUMN ocr_enabled BOOLEAN DEFAULT 'true' NOT NULL;

ALTER TABLE licence_requests ENABLE ROW LEVEL SECURITY;

ALTER TABLE licence_requests FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON licence_requests USING (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid))) WITH CHECK (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid)));

ALTER TABLE billing_entries ENABLE ROW LEVEL SECURITY;

ALTER TABLE billing_entries FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON billing_entries USING (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid))) WITH CHECK (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid)));

ALTER TABLE support_tickets ENABLE ROW LEVEL SECURITY;

ALTER TABLE support_tickets FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON support_tickets USING (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid))) WITH CHECK (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid)));

ALTER TABLE support_messages ENABLE ROW LEVEL SECURITY;

ALTER TABLE support_messages FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON support_messages USING (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid))) WITH CHECK (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid)));

ALTER TABLE module_prices ENABLE ROW LEVEL SECURITY;

ALTER TABLE module_prices FORCE ROW LEVEL SECURITY;

CREATE POLICY read_all ON module_prices FOR SELECT USING (true);

CREATE POLICY platform_write ON module_prices FOR ALL USING (((select current_setting('app.bypass_rls', true)) = 'on')) WITH CHECK (((select current_setting('app.bypass_rls', true)) = 'on'));
UPDATE smartged.alembic_version SET version_num='0012' WHERE smartged.alembic_version.version_num = '0011';
GRANT SELECT, INSERT, UPDATE, DELETE ON smartged.module_prices, smartged.licence_requests, smartged.support_tickets, smartged.billing_entries, smartged.support_messages TO smartged_app;
