"""Phase 5: workflow definitions, instances and tasks

Revision ID: 0008
Revises: 0007
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None

BYPASS = "((select current_setting('app.bypass_rls', true)) = 'on')"
OWN = "(tenant_id = (select nullif(current_setting('app.tenant_id', true), '')::uuid))"
TABLES = ["workflow_definitions", "workflow_instances", "workflow_tasks"]


def _base() -> list[sa.Column]:
    return [
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    ]


def upgrade() -> None:
    op.create_table(
        "workflow_definitions", *_base(),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("description", sa.String(length=1000), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("trigger", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("steps", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("reject_document", sa.Boolean(), nullable=False),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], name=op.f("fk_workflow_definitions_created_by_users")),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name=op.f("fk_workflow_definitions_tenant_id_tenants"),
                                ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_workflow_definitions")),
    )
    op.create_index("ix_workflow_definitions_created_by_fk", "workflow_definitions", ["created_by"])
    op.create_index(op.f("ix_workflow_definitions_tenant_id"), "workflow_definitions", ["tenant_id"])

    op.create_table(
        "workflow_instances", *_base(),
        sa.Column("definition_id", sa.UUID(), nullable=True),
        sa.Column("definition_name", sa.String(length=160), nullable=False),
        sa.Column("definition_version", sa.Integer(), nullable=False),
        sa.Column("document_id", sa.UUID(), nullable=False),
        sa.Column("status", sa.Enum("running", "approved", "rejected", "cancelled", name="workflow_instance_status"),
                  nullable=False),
        sa.Column("current_step", sa.Integer(), nullable=False),
        sa.Column("steps", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("reject_document", sa.Boolean(), nullable=False),
        sa.Column("started_by", sa.UUID(), nullable=True),
        sa.Column("trigger", sa.String(length=20), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["definition_id"], ["workflow_definitions.id"],
                                name=op.f("fk_workflow_instances_definition_id_workflow_definitions"), ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], name=op.f("fk_workflow_instances_document_id_documents"),
                                ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["started_by"], ["users.id"], name=op.f("fk_workflow_instances_started_by_users")),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name=op.f("fk_workflow_instances_tenant_id_tenants"),
                                ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_workflow_instances")),
    )
    op.create_index("ix_workflow_instances_definition_id_fk", "workflow_instances", ["definition_id"])
    op.create_index("ix_workflow_instances_document", "workflow_instances", ["document_id", "status"])
    op.create_index("ix_workflow_instances_started_by_fk", "workflow_instances", ["started_by"])
    op.create_index(op.f("ix_workflow_instances_tenant_id"), "workflow_instances", ["tenant_id"])

    op.create_table(
        "workflow_tasks", *_base(),
        sa.Column("instance_id", sa.UUID(), nullable=False),
        sa.Column("step_index", sa.Integer(), nullable=False),
        sa.Column("step_name", sa.String(length=160), nullable=False),
        sa.Column("assignee_id", sa.UUID(), nullable=False),
        sa.Column("status", sa.Enum("pending", "approved", "rejected", "cancelled", name="workflow_task_status"),
                  nullable=False),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reminded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("escalated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_escalation", sa.Boolean(), nullable=False),
        sa.Column("decided_by", sa.UUID(), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["assignee_id"], ["users.id"], name=op.f("fk_workflow_tasks_assignee_id_users"),
                                ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["decided_by"], ["users.id"], name=op.f("fk_workflow_tasks_decided_by_users")),
        sa.ForeignKeyConstraint(["instance_id"], ["workflow_instances.id"],
                                name=op.f("fk_workflow_tasks_instance_id_workflow_instances"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name=op.f("fk_workflow_tasks_tenant_id_tenants"),
                                ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_workflow_tasks")),
    )
    op.create_index("ix_workflow_tasks_assignee", "workflow_tasks", ["tenant_id", "assignee_id", "status"])
    op.create_index("ix_workflow_tasks_decided_by_fk", "workflow_tasks", ["decided_by"])
    op.create_index("ix_workflow_tasks_due", "workflow_tasks", ["status", "due_at"])
    op.create_index("ix_workflow_tasks_instance", "workflow_tasks", ["instance_id", "step_index"])
    op.create_index(op.f("ix_workflow_tasks_tenant_id"), "workflow_tasks", ["tenant_id"])

    for table in TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY tenant_isolation ON {table} USING ({BYPASS} OR {OWN}) WITH CHECK ({BYPASS} OR {OWN})")


def downgrade() -> None:
    for table in TABLES:
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table}")
    op.drop_table("workflow_tasks")
    op.drop_table("workflow_instances")
    op.drop_table("workflow_definitions")
    op.execute("DROP TYPE IF EXISTS workflow_task_status")
    op.execute("DROP TYPE IF EXISTS workflow_instance_status")
