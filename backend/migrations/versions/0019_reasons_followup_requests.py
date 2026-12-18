"""Rejection/hold reasons, follow-up reminders, document information requests, default "Refusés ou en attente" view

Revision ID: 0019
Revises: 0018
"""
import sqlalchemy as sa
from alembic import op

revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None

BYPASS = "((select current_setting('app.bypass_rls', true)) = 'on')"
OWN = "(tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid))"
VIEW_FILTERS = '{"attention": true, "recursive": true, "meta": {}, "sort": "updated_at", "order": "desc", "mine": false}'


def upgrade() -> None:
    op.add_column("documents", sa.Column("on_hold", sa.Boolean(), server_default="false", nullable=False))
    op.add_column("documents", sa.Column("status_reason", sa.Text(), nullable=True))
    op.add_column("documents", sa.Column("status_reason_kind", sa.String(length=20), nullable=True))
    op.add_column("documents", sa.Column("status_reason_by", sa.UUID(), nullable=True))
    op.add_column("documents", sa.Column("status_reason_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("documents", sa.Column("follow_up_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("documents", sa.Column("follow_up_count", sa.Integer(), server_default="0", nullable=False))
    op.create_foreign_key(op.f("fk_documents_status_reason_by_users"), "documents", "users", ["status_reason_by"], ["id"])
    op.create_index("ix_documents_status_reason_by_fk", "documents", ["status_reason_by"])
    op.create_index("ix_documents_follow_up", "documents", ["follow_up_at"], postgresql_where=sa.text("follow_up_at IS NOT NULL"))
    op.create_table(
        "document_requests",
        sa.Column("document_id", sa.UUID(), nullable=False),
        sa.Column("from_user_id", sa.UUID(), nullable=False),
        sa.Column("to_user_id", sa.UUID(), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("response", sa.Text(), nullable=True),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("answered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reminded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], name=op.f("fk_document_requests_document_id_documents"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["from_user_id"], ["users.id"], name=op.f("fk_document_requests_from_user_id_users")),
        sa.ForeignKeyConstraint(["to_user_id"], ["users.id"], name=op.f("fk_document_requests_to_user_id_users")),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name=op.f("fk_document_requests_tenant_id_tenants"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_document_requests")),
    )
    op.create_index("ix_document_requests_to", "document_requests", ["tenant_id", "to_user_id", "status"])
    op.create_index("ix_document_requests_from_user_id_fk", "document_requests", ["from_user_id"])
    op.create_index("ix_document_requests_document_id_fk", "document_requests", ["document_id"])
    op.create_index(op.f("ix_document_requests_tenant_id"), "document_requests", ["tenant_id"])
    op.execute("ALTER TABLE document_requests ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE document_requests FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY tenant_isolation ON document_requests USING ({BYPASS} OR {OWN}) WITH CHECK ({BYPASS} OR {OWN})")
    # Built-in shared view for every existing organisation (new ones get it at provisioning)
    op.execute("SELECT set_config('app.bypass_rls', 'on', true)")
    op.execute(f"""INSERT INTO document_views (id, tenant_id, scope, owner_id, name, description, icon, filters, is_default, position, created_at, updated_at)
        SELECT gen_random_uuid(), t.id, 'tenant', NULL, 'Refusés ou en attente',
               'Documents refusés (y compris dans un workflow) ou mis en attente, avec leur motif', 'alert-triangle',
               '{VIEW_FILTERS}'::jsonb, false, -10, now(), now()
        FROM tenants t
        WHERE NOT EXISTS (SELECT 1 FROM document_views v WHERE v.tenant_id = t.id AND v.name = 'Refusés ou en attente')""")


def downgrade() -> None:
    op.execute("SELECT set_config('app.bypass_rls', 'on', true)")
    op.execute("DELETE FROM document_views WHERE name = 'Refusés ou en attente' AND scope = 'tenant'")
    op.execute("DROP POLICY IF EXISTS tenant_isolation ON document_requests")
    op.drop_table("document_requests")
    op.drop_index("ix_documents_follow_up", table_name="documents")
    op.drop_index("ix_documents_status_reason_by_fk", table_name="documents")
    op.drop_constraint(op.f("fk_documents_status_reason_by_users"), "documents", type_="foreignkey")
    for c in ("follow_up_count", "follow_up_at", "status_reason_at", "status_reason_by", "status_reason_kind", "status_reason", "on_hold"):
        op.drop_column("documents", c)
