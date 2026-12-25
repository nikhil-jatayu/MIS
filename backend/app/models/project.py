from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin
from app.models.enums import (
    Department,
    Priority,
    ProductionStage,
    ProjectStatus,
    ProjectType,
    TestResult,
)
from app.models.types import enum_type

if TYPE_CHECKING:
    from app.models.bom import BOM, BOMComponent
    from app.models.inventory import InventoryItem
    from app.models.user import User


class Project(TimestampMixin, Base):
    __tablename__ = "projects"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    type: Mapped[ProjectType] = mapped_column(
        enum_type(ProjectType, "project_type", 30), nullable=False
    )
    status: Mapped[ProjectStatus] = mapped_column(
        enum_type(ProjectStatus, "project_status", 40),
        nullable=False,
        default=ProjectStatus.PENDING_INVENTORY,
        index=True,
    )
    priority: Mapped[Priority] = mapped_column(
        enum_type(Priority, "project_priority", 20),
        nullable=False,
        default=Priority.MEDIUM,
        index=True,
    )
    start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    estimated_completion_date: Mapped[date | None] = mapped_column(
        Date, nullable=True, index=True, comment="Estimated completion date for the project"
    )
    estimated_completion_set_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    estimated_completion_set_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    estimated_completion_edited_by_member: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default="false",
        comment="True once an assigned team member has used their one-time estimate edit",
    )
    created_by: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    status_changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    progress_percent: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, default=0, server_default="0"
    )
    delay_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    paused_from_status: Mapped[ProjectStatus | None] = mapped_column(
        enum_type(ProjectStatus, "paused_project_status", 40), nullable=True
    )
    test_result: Mapped[TestResult | None] = mapped_column(
        enum_type(TestResult, "test_result", 10), nullable=True
    )
    test_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    tested_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    tested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    assigned_tester_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    bom_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("boms.id", ondelete="SET NULL"), nullable=True, index=True
    )
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    completed_quantity: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    assignee_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )

    creator: Mapped["User"] = relationship(
        back_populates="created_projects", foreign_keys=[created_by], lazy="raise"
    )
    tester: Mapped["User | None"] = relationship(foreign_keys=[tested_by], lazy="raise")
    assigned_tester: Mapped["User | None"] = relationship(
        foreign_keys=[assigned_tester_id], lazy="raise"
    )
    estimate_setter: Mapped["User | None"] = relationship(
        foreign_keys=[estimated_completion_set_by], lazy="raise"
    )
    bom: Mapped["BOM | None"] = relationship(foreign_keys=[bom_id], lazy="raise")
    assignee: Mapped["User | None"] = relationship(foreign_keys=[assignee_id], lazy="raise")
    members: Mapped[list["ProjectMember"]] = relationship(
        back_populates="project",
        cascade="all, delete-orphan",
        lazy="raise",
        order_by="ProjectMember.created_at",
    )
    bom_lines: Mapped[list["ProjectBOM"]] = relationship(
        back_populates="project",
        cascade="all, delete-orphan",
        lazy="raise",
        order_by="ProjectBOM.created_at",
    )
    stages: Mapped[list["ProjectStage"]] = relationship(
        back_populates="project",
        cascade="all, delete-orphan",
        lazy="raise",
        order_by="ProjectStage.sequence",
    )

    __table_args__ = (
        CheckConstraint("progress_percent >= 0 AND progress_percent <= 100", name="progress_range"),
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint("completed_quantity >= 0", name="completed_quantity_non_negative"),
    )

    @property
    def is_inventory_ready(self) -> bool:
        return all(line.quantity_allocated >= line.quantity_required for line in self.bom_lines)

    @property
    def allocated_units(self) -> int:
        """Whole units fully covered by quantities already allocated to this project."""
        if not self.bom_lines or self.quantity <= 0:
            return 0
        units = self.quantity
        for line in self.bom_lines:
            if line.quantity_required <= 0:
                continue
            line_units = (line.quantity_allocated * self.quantity) // line.quantity_required
            units = min(units, line_units)
        return max(units, 0)

    @property
    def max_producible_quantity(self) -> int:
        """Maximum units coverable by allocated stock plus free inventory."""
        if not self.bom_lines or self.quantity <= 0:
            return 0
        units = self.quantity
        for line in self.bom_lines:
            if line.quantity_required <= 0:
                continue
            available = int(line.item.quantity_available or 0)
            coverage = line.quantity_allocated + available
            line_units = (coverage * self.quantity) // line.quantity_required
            units = min(units, line_units)
        return max(units, 0)

    @property
    def shortage_count(self) -> int:
        return sum(1 for line in self.bom_lines if line.quantity_shortage > 0)

    @property
    def department_progress(self) -> list[dict[str, object]]:
        from app.core.progress_math import aggregate_department_progress

        return aggregate_department_progress(self.stages)

    @property
    def pending_days(self) -> int:
        from datetime import UTC, datetime

        anchor = self.status_changed_at
        if anchor.tzinfo is None:
            anchor = anchor.replace(tzinfo=UTC)
        return max((datetime.now(UTC).date() - anchor.date()).days, 0)

    def __repr__(self) -> str:  # pragma: no cover
        return f"<Project {self.name} ({self.status})>"


class ProjectMember(Base):
    __tablename__ = "project_members"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    department: Mapped[Department | None] = mapped_column(
        enum_type(Department, "department", 20), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    project: Mapped["Project"] = relationship(back_populates="members", lazy="raise")
    user: Mapped["User"] = relationship(back_populates="project_memberships", lazy="raise")

    __table_args__ = (UniqueConstraint("project_id", "user_id", name="uq_project_member"),)


class ProjectBOM(TimestampMixin, Base):
    __tablename__ = "project_bom"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    item_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("inventory_items.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    quantity_required: Mapped[int] = mapped_column(Integer, nullable=False)
    quantity_allocated: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    bom_component_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid,
        ForeignKey("bom_components.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
        comment="Set when the line was derived from a reusable BOM template",
    )

    project: Mapped["Project"] = relationship(back_populates="bom_lines", lazy="raise")
    item: Mapped["InventoryItem"] = relationship(back_populates="bom_lines", lazy="raise")
    bom_component: Mapped["BOMComponent | None"] = relationship(lazy="raise")

    __table_args__ = (
        UniqueConstraint("project_id", "item_id", name="uq_project_bom_item"),
        CheckConstraint("quantity_required > 0", name="bom_required_positive"),
        CheckConstraint("quantity_allocated >= 0", name="bom_allocated_non_negative"),
        CheckConstraint(
            "quantity_allocated <= quantity_required",
            name="bom_allocated_within_required",
        ),
    )

    @property
    def quantity_shortage(self) -> int:
        return max(self.quantity_required - self.quantity_allocated, 0)


class ProjectStage(TimestampMixin, Base):
    """Quantity-tracked stage of a Production project workflow."""

    __tablename__ = "project_stages"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    stage: Mapped[ProductionStage] = mapped_column(
        enum_type(ProductionStage, "production_stage", 30), nullable=False, index=True
    )
    sequence: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    department: Mapped[Department] = mapped_column(
        enum_type(Department, "department", 20), nullable=False, index=True
    )
    quantity_received: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    quantity_completed: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    project: Mapped["Project"] = relationship(back_populates="stages", lazy="raise")

    __table_args__ = (
        UniqueConstraint("project_id", "stage", name="uq_project_stage"),
        UniqueConstraint("project_id", "sequence", name="uq_project_stage_sequence"),
        CheckConstraint("quantity_received >= 0", name="stage_received_non_negative"),
        CheckConstraint("quantity_completed >= 0", name="stage_completed_non_negative"),
        CheckConstraint(
            "quantity_completed <= quantity_received", name="stage_completed_within_received"
        ),
    )

    @property
    def progress_percent(self) -> float:
        from app.core.progress_math import percent

        return percent(self.quantity_completed, self.quantity_received)

    @property
    def quantity_remaining(self) -> int:
        return max(self.quantity_received - self.quantity_completed, 0)

    @property
    def is_completed(self) -> bool:
        return self.quantity_received > 0 and self.quantity_completed >= self.quantity_received
