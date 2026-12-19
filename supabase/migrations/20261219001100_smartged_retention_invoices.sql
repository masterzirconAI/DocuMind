ALTER TABLE document_types ADD COLUMN retention_rule JSONB;
ALTER TABLE documents ADD COLUMN retention_until DATE;
ALTER TABLE documents ADD COLUMN retention_status VARCHAR(30);
ALTER TABLE documents ADD COLUMN legal_hold BOOLEAN DEFAULT 'false' NOT NULL;
ALTER TABLE documents ADD COLUMN legal_hold_reason TEXT;
ALTER TABLE documents ADD COLUMN legal_hold_by UUID;
ALTER TABLE documents ADD COLUMN legal_hold_at TIMESTAMP WITH TIME ZONE;
ALTER TABLE documents ADD CONSTRAINT fk_documents_legal_hold_by_users FOREIGN KEY(legal_hold_by) REFERENCES users (id);
CREATE INDEX ix_documents_legal_hold_by_fk ON documents (legal_hold_by);
CREATE INDEX ix_documents_retention ON documents (tenant_id, retention_until) WHERE retention_until IS NOT NULL;
UPDATE smartged.alembic_version SET version_num='0021' WHERE smartged.alembic_version.version_num = '0020';
CREATE TABLE invoices (
    number VARCHAR(30) NOT NULL, 
    issued_on DATE NOT NULL, 
    due_on DATE NOT NULL, 
    status VARCHAR(20) NOT NULL, 
    currency VARCHAR(3) NOT NULL, 
    subtotal_cents BIGINT NOT NULL, 
    vat_rate FLOAT NOT NULL, 
    vat_cents BIGINT NOT NULL, 
    total_cents BIGINT NOT NULL, 
    lines JSONB NOT NULL, 
    seller JSONB NOT NULL, 
    buyer JSONB NOT NULL, 
    paid_on DATE, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    id UUID NOT NULL, 
    tenant_id UUID NOT NULL, 
    CONSTRAINT pk_invoices PRIMARY KEY (id), 
    CONSTRAINT fk_invoices_tenant_id_tenants FOREIGN KEY(tenant_id) REFERENCES tenants (id) ON DELETE CASCADE, 
    CONSTRAINT uq_invoices_number UNIQUE (number)
);
CREATE INDEX ix_invoices_tenant_issued ON invoices (tenant_id, issued_on);
CREATE INDEX ix_invoices_tenant_id ON invoices (tenant_id);
ALTER TABLE billing_entries ADD COLUMN invoice_id UUID;
ALTER TABLE billing_entries ADD CONSTRAINT fk_billing_entries_invoice_id_invoices FOREIGN KEY(invoice_id) REFERENCES invoices (id) ON DELETE SET NULL;
CREATE INDEX ix_billing_entries_invoice_id_fk ON billing_entries (invoice_id);
ALTER TABLE invoices ENABLE ROW LEVEL SECURITY;
ALTER TABLE invoices FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON invoices USING (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid))) WITH CHECK (((select current_setting('app.bypass_rls', true)) = 'on') OR (tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid)));
UPDATE smartged.alembic_version SET version_num='0022' WHERE smartged.alembic_version.version_num = '0021';
