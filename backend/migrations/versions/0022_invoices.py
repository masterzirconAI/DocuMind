"""Invoices issued by the platform to tenants

Revision ID: 0022
Revises: 0021
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0022"
down_revision = "0021"
branch_labels = None
depends_on = None

BYPASS = "((select current_setting('app.bypass_rls', true)) = 'on')"
OWN = "(tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid))"


def upgrade() -> None:
    op.create_table(
        "invoices",
        sa.Column("number", sa.String(length=30), nullable=False),
        sa.Column("issued_on", sa.Date(), nullable=False),
        sa.Column("due_on", sa.Date(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("subtotal_cents", sa.BigInteger(), nullable=False),
        sa.Column("vat_rate", sa.Float(), nullable=False),
        sa.Column("vat_cents", sa.BigInteger(), nullable=False),
        sa.Column("total_cents", sa.BigInteger(), nullable=False),
        sa.Column("lines", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("seller", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("buyer", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("paid_on", sa.Date(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name=op.f("fk_invoices_tenant_id_tenants"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_invoices")),
        sa.UniqueConstraint("number", name="uq_invoices_number"),
    )
    op.create_index("ix_invoices_tenant_issued", "invoices", ["tenant_id", "issued_on"])
    op.create_index(op.f("ix_invoices_tenant_id"), "invoices", ["tenant_id"])
    op.add_column("billing_entries", sa.Column("invoice_id", sa.UUID(), nullable=True))
    op.create_foreign_key(op.f("fk_billing_entries_invoice_id_invoices"), "billing_entries", "invoices", ["invoice_id"], ["id"],
                          ondelete="SET NULL")
    op.create_index("ix_billing_entries_invoice_id_fk", "billing_entries", ["invoice_id"])
    op.execute("ALTER TABLE invoices ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE invoices FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY tenant_isolation ON invoices USING ({BYPASS} OR {OWN}) WITH CHECK ({BYPASS} OR {OWN})")


def downgrade() -> None:
    op.drop_index("ix_billing_entries_invoice_id_fk", table_name="billing_entries")
    op.drop_constraint(op.f("fk_billing_entries_invoice_id_invoices"), "billing_entries", type_="foreignkey")
    op.drop_column("billing_entries", "invoice_id")
    op.execute("DROP POLICY IF EXISTS tenant_isolation ON invoices")
    op.drop_table("invoices")
