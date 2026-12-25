"""consolidate BOM, workflow, procurement and progress migrations

Revision ID: f1a2b3c4d5e6
Revises: c4d5e6f7a8b9
Create Date: 2026-12-24
"""
from __future__ import annotations

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy import text

# revision identifiers, used by Alembic.
revision: str = "f1a2b3c4d5e6"
down_revision: str | None = "c4d5e6f7a8b9"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NEW_STAGE_ORDER = ("STORE", "PRODUCTION", "TESTING", "QUALITY", "DISPATCH")

STATUS_REMAP = {
    "ASSEMBLY": "QUALITY",
    "FINAL_TESTING": "TESTING",
    "PACKAGING": "DISPATCH",
}

DEPARTMENT_REMAP = {
    "assembly": "quality",
    "packaging": "dispatch",
}


def _update(query: str, **params) -> None:
    op.execute(text(query).bindparams(**params))


def _remap_statuses(table: str, column: str) -> None:
    for old, new in STATUS_REMAP.items():
        _update(
            f"UPDATE {table} SET {column} = :new WHERE {column} = :old",  # noqa: S608
            new=new,
            old=old,
        )


def _remap_departments(table: str, column: str) -> None:
    for old, new in DEPARTMENT_REMAP.items():
        _update(
            f"UPDATE {table} SET {column} = :new WHERE {column} = :old",  # noqa: S608
            new=new,
            old=old,
        )


def upgrade() -> None:
    op.create_table(
        "boms",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("boms_created_by_fkey"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("boms_pkey")),
    )
    op.create_index(op.f("ix_boms_created_by"), "boms", ["created_by"], unique=False)
    op.create_index(op.f("ix_boms_name"), "boms", ["name"], unique=True)

    op.create_table(
        "bom_components",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("bom_id", sa.Uuid(), nullable=False),
        sa.Column("item_id", sa.Uuid(), nullable=False),
        sa.Column("quantity_per_unit", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "quantity_per_unit > 0",
            name=op.f("ck_bom_components_quantity_per_unit_positive"),
        ),
        sa.ForeignKeyConstraint(
            ["bom_id"],
            ["boms.id"],
            name=op.f("bom_components_bom_id_fkey"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["item_id"],
            ["inventory_items.id"],
            name=op.f("bom_components_item_id_fkey"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("bom_components_pkey")),
        sa.UniqueConstraint("bom_id", "item_id", name="uq_bom_component_item"),
    )
    op.create_index(
        op.f("ix_bom_components_bom_id"), "bom_components", ["bom_id"], unique=False
    )
    op.create_index(
        op.f("ix_bom_components_item_id"), "bom_components", ["item_id"], unique=False
    )

    op.add_column("projects", sa.Column("bom_id", sa.Uuid(), nullable=True))
    op.add_column(
        "projects",
        sa.Column("quantity", sa.Integer(), server_default="1", nullable=False),
    )
    op.add_column(
        "projects",
        sa.Column("completed_quantity", sa.Integer(), server_default="0", nullable=False),
    )
    op.add_column("projects", sa.Column("assignee_id", sa.Uuid(), nullable=True))
    op.create_check_constraint(
        op.f("ck_projects_quantity_positive"), "projects", "quantity > 0"
    )
    op.create_check_constraint(
        op.f("ck_projects_completed_quantity_non_negative"),
        "projects",
        "completed_quantity >= 0",
    )
    op.create_foreign_key(
        op.f("projects_bom_id_fkey"),
        "projects",
        "boms",
        ["bom_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        op.f("projects_assignee_id_fkey"),
        "projects",
        "users",
        ["assignee_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(op.f("ix_projects_bom_id"), "projects", ["bom_id"], unique=False)
    op.create_index(
        op.f("ix_projects_assignee_id"), "projects", ["assignee_id"], unique=False
    )

    op.add_column(
        "project_bom", sa.Column("bom_component_id", sa.Uuid(), nullable=True)
    )
    op.create_foreign_key(
        op.f("project_bom_bom_component_id_fkey"),
        "project_bom",
        "bom_components",
        ["bom_component_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        op.f("ix_project_bom_bom_component_id"),
        "project_bom",
        ["bom_component_id"],
        unique=False,
    )

    op.create_table(
        "project_stages",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("stage", sa.String(length=30), nullable=False),
        sa.Column("sequence", sa.SmallInteger(), nullable=False),
        sa.Column("department", sa.String(length=20), nullable=False),
        sa.Column(
            "quantity_received", sa.Integer(), server_default="0", nullable=False
        ),
        sa.Column(
            "quantity_completed", sa.Integer(), server_default="0", nullable=False
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "quantity_received >= 0",
            name=op.f("ck_project_stages_stage_received_non_negative"),
        ),
        sa.CheckConstraint(
            "quantity_completed >= 0",
            name=op.f("ck_project_stages_stage_completed_non_negative"),
        ),
        sa.CheckConstraint(
            "quantity_completed <= quantity_received",
            name=op.f("ck_project_stages_stage_completed_within_received"),
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("project_stages_project_id_fkey"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("project_stages_pkey")),
        sa.UniqueConstraint("project_id", "stage", name="uq_project_stage"),
        sa.UniqueConstraint("project_id", "sequence", name="uq_project_stage_sequence"),
    )
    op.create_index(
        op.f("ix_project_stages_project_id"),
        "project_stages",
        ["project_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_project_stages_stage"), "project_stages", ["stage"], unique=False
    )
    op.create_index(
        op.f("ix_project_stages_department"),
        "project_stages",
        ["department"],
        unique=False,
    )

    op.add_column("progress_logs", sa.Column("stage", sa.String(length=30), nullable=True))
    op.add_column(
        "progress_logs", sa.Column("quantity_completed", sa.Integer(), nullable=True)
    )
    op.add_column(
        "progress_logs", sa.Column("quantity_received", sa.Integer(), nullable=True)
    )
    op.create_index(
        op.f("ix_progress_logs_stage"), "progress_logs", ["stage"], unique=False
    )

    op.execute(
        "UPDATE projects SET status = 'IN_PROGRESS' "
        "WHERE type = 'RND' AND status <> 'COMPLETED'"
    )
    op.execute(
        "UPDATE projects p SET assignee_id = COALESCE("
        "(SELECT pm.user_id FROM project_members pm "
        "WHERE pm.project_id = p.id ORDER BY pm.created_at, pm.id LIMIT 1), "
        "p.created_by) "
        "WHERE p.type = 'RND' AND p.assignee_id IS NULL"
    )

    op.create_table(
        "purchase_request_items",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("purchase_request_id", sa.Uuid(), nullable=False),
        sa.Column("item_id", sa.Uuid(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["item_id"],
            ["inventory_items.id"],
            name=op.f("purchase_request_items_item_id_fkey"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["purchase_request_id"],
            ["purchase_requests.id"],
            name=op.f("purchase_request_items_purchase_request_id_fkey"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("purchase_request_items_pkey")),
        sa.UniqueConstraint(
            "purchase_request_id",
            "item_id",
            name="uq_purchase_request_item",
        ),
        sa.CheckConstraint(
            "quantity > 0",
            name=op.f("ck_purchase_request_items_purchase_request_item_quantity_positive"),
        ),
    )
    op.create_index(
        op.f("ix_purchase_request_items_purchase_request_id"),
        "purchase_request_items",
        ["purchase_request_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_purchase_request_items_item_id"),
        "purchase_request_items",
        ["item_id"],
        unique=False,
    )
    op.alter_column(
        "purchase_requests", "item_id", existing_type=sa.Uuid(), nullable=True
    )
    op.alter_column(
        "purchase_requests", "quantity", existing_type=sa.Integer(), nullable=True
    )
    op.execute(
        """
        INSERT INTO purchase_request_items (id, purchase_request_id, item_id, quantity)
        SELECT md5(random()::text || clock_timestamp()::text)::uuid, id, item_id, quantity
        FROM purchase_requests
        WHERE item_id IS NOT NULL AND quantity IS NOT NULL
          AND NOT EXISTS (
              SELECT 1 FROM purchase_request_items pri
              WHERE pri.purchase_request_id = purchase_requests.id
          )
        """
    )

    _remap_departments("users", "department")
    _remap_departments("project_members", "department")

    # Project statuses (current and paused-from).
    _remap_statuses("projects", "status")
    _remap_statuses("projects", "paused_from_status")

    # Stage rows: merge FINAL_TESTING into TESTING (unique per project+stage),
    # then rename ASSEMBLY -> QUALITY and PACKAGING -> DISPATCH.
    _update(
        """
        UPDATE project_stages AS t
        SET quantity_received = GREATEST(t.quantity_received, f.quantity_received),
            quantity_completed = GREATEST(t.quantity_completed, f.quantity_completed)
        FROM project_stages AS f
        WHERE f.project_id = t.project_id
          AND f.stage = 'FINAL_TESTING'
          AND t.stage = 'TESTING'
        """
    )
    _update("DELETE FROM project_stages WHERE stage = 'FINAL_TESTING'")
    _update("UPDATE project_stages SET stage = 'QUALITY' WHERE stage = 'ASSEMBLY'")
    _update("UPDATE project_stages SET stage = 'DISPATCH' WHERE stage = 'PACKAGING'")
    _remap_departments("project_stages", "department")

    # Re-sequence surviving stages to match the new pipeline order.
    for index, stage in enumerate(NEW_STAGE_ORDER, start=1):
        _update(
            "UPDATE project_stages SET sequence = :seq WHERE stage = :stage",
            seq=index,
            stage=stage,
        )

    op.alter_column(
        "progress_logs",
        "progress_percent",
        existing_type=sa.Integer(),
        nullable=True,
    )

    op.create_check_constraint(
        op.f("ck_project_bom_bom_allocated_within_required"),
        "project_bom",
        "quantity_allocated <= quantity_required",
    )

    op.alter_column(
        "project_bom",
        "bom_component_id",
        comment="Set when the line was derived from a reusable BOM template",
    )
    op.drop_column("alerts", "notified_at")


def downgrade() -> None:
    op.add_column(
        "alerts",
        sa.Column("notified_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.alter_column("project_bom", "bom_component_id", comment=None)
    op.drop_constraint(
        op.f("ck_project_bom_bom_allocated_within_required"),
        "project_bom",
        type_="check",
    )

    op.execute("UPDATE progress_logs SET progress_percent = 0 WHERE progress_percent IS NULL")
    op.alter_column(
        "progress_logs",
        "progress_percent",
        existing_type=sa.Integer(),
        nullable=False,
    )

    _update("UPDATE project_stages SET stage = 'ASSEMBLY' WHERE stage = 'QUALITY'")
    _update("UPDATE project_stages SET stage = 'PACKAGING' WHERE stage = 'DISPATCH'")
    for index, stage in enumerate(
        ("STORE", "PRODUCTION", "TESTING", "ASSEMBLY", "PACKAGING"), start=1
    ):
        _update(
            "UPDATE project_stages SET sequence = :seq WHERE stage = :stage",
            seq=index,
            stage=stage,
        )
    _remap_departments("project_members", "department")
    _remap_departments("users", "department")
    inverse_status = {new: old for old, new in STATUS_REMAP.items()}
    for old, new in inverse_status.items():
        _update(
            "UPDATE projects SET status = :new WHERE status = :old", new=new, old=old
        )
        _update(
            "UPDATE projects SET paused_from_status = :new WHERE paused_from_status = :old",
            new=new,
            old=old,
        )

    op.execute(
        """
        DELETE FROM purchase_requests
        WHERE item_id IS NULL OR quantity IS NULL
        """
    )
    op.alter_column(
        "purchase_requests", "quantity", existing_type=sa.Integer(), nullable=False
    )
    op.alter_column(
        "purchase_requests", "item_id", existing_type=sa.Uuid(), nullable=False
    )
    op.drop_index(
        op.f("ix_purchase_request_items_item_id"),
        table_name="purchase_request_items",
    )
    op.drop_index(
        op.f("ix_purchase_request_items_purchase_request_id"),
        table_name="purchase_request_items",
    )
    op.drop_table("purchase_request_items")

    op.execute(
        "UPDATE projects SET status = 'PENDING_INVENTORY' "
        "WHERE type = 'RND' AND status = 'IN_PROGRESS'"
    )
    op.drop_index(op.f("ix_progress_logs_stage"), table_name="progress_logs")
    op.drop_column("progress_logs", "quantity_received")
    op.drop_column("progress_logs", "quantity_completed")
    op.drop_column("progress_logs", "stage")

    op.drop_index(op.f("ix_project_stages_department"), table_name="project_stages")
    op.drop_index(op.f("ix_project_stages_stage"), table_name="project_stages")
    op.drop_index(op.f("ix_project_stages_project_id"), table_name="project_stages")
    op.drop_table("project_stages")

    op.drop_index(op.f("ix_project_bom_bom_component_id"), table_name="project_bom")
    op.drop_constraint(
        op.f("project_bom_bom_component_id_fkey"),
        "project_bom",
        type_="foreignkey",
    )
    op.drop_column("project_bom", "bom_component_id")

    op.drop_index(op.f("ix_projects_assignee_id"), table_name="projects")
    op.drop_index(op.f("ix_projects_bom_id"), table_name="projects")
    op.drop_constraint(op.f("projects_assignee_id_fkey"), "projects", type_="foreignkey")
    op.drop_constraint(op.f("projects_bom_id_fkey"), "projects", type_="foreignkey")
    op.drop_constraint(
        op.f("ck_projects_completed_quantity_non_negative"),
        "projects",
        type_="check",
    )
    op.drop_constraint(
        op.f("ck_projects_quantity_positive"), "projects", type_="check"
    )
    op.drop_column("projects", "assignee_id")
    op.drop_column("projects", "completed_quantity")
    op.drop_column("projects", "quantity")
    op.drop_column("projects", "bom_id")

    op.drop_index(op.f("ix_bom_components_item_id"), table_name="bom_components")
    op.drop_index(op.f("ix_bom_components_bom_id"), table_name="bom_components")
    op.drop_table("bom_components")
    op.drop_index(op.f("ix_boms_name"), table_name="boms")
    op.drop_index(op.f("ix_boms_created_by"), table_name="boms")
    op.drop_table("boms")
