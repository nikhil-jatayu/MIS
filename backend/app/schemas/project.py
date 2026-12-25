from __future__ import annotations

from datetime import date, datetime
from uuid import UUID

from pydantic import AliasChoices, Field, field_validator, model_validator

from app.models.enums import (
    Department,
    Priority,
    ProductionStage,
    ProjectStatus,
    ProjectType,
    TestResult,
)
from app.schemas.bom import BOMSummary
from app.schemas.common import ORMModel
from app.schemas.inventory import InventoryItemRead
from app.schemas.user import UserSummary


class ProjectMemberInput(ORMModel):
    user_id: UUID
    department: Department | None = Field(default=None)


class ProjectBOMInput(ORMModel):
    item_id: UUID
    quantity_required: int = Field(gt=0, le=1_000_000)


class ProjectCreate(ORMModel):
    name: str = Field(min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=5000)
    type: ProjectType
    priority: Priority = Priority.MEDIUM
    start_date: date | None = None
    end_date: date | None = None
    estimated_completion_date: date | None = None
    members: list[ProjectMemberInput] = Field(default_factory=list)
    bom_id: UUID | None = None
    quantity: int | None = Field(default=None, gt=0, le=1_000_000_000)
    assignee_id: UUID | None = Field(
        default=None,
        validation_alias=AliasChoices("assignee_id", "assigned_to", "assigned_user_id"),
    )
    components: list[ProjectBOMInput] = Field(
        default_factory=list,
        validation_alias=AliasChoices("components", "bom"),
    )

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        return value.strip()

    @field_validator("description")
    @classmethod
    def strip_description(cls, value: str | None) -> str | None:
        return value.strip() if value else None

    @model_validator(mode="after")
    def validate_project(self) -> "ProjectCreate":
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValueError("End date must be on or after the start date")
        if (
            self.estimated_completion_date
            and self.start_date
            and self.estimated_completion_date < self.start_date
        ):
            raise ValueError("Estimated completion date must be on or after the start date")
        user_ids = [member.user_id for member in self.members]
        if len(user_ids) != len(set(user_ids)):
            raise ValueError("A user can only be assigned once per project")
        item_ids = [line.item_id for line in self.components]
        if len(item_ids) != len(set(item_ids)):
            raise ValueError("Each inventory item may only appear once in the direct components")

        if self.type == ProjectType.PRODUCTION:
            if self.quantity is None:
                raise ValueError("Project quantity is required for Production projects")
            if self.components:
                raise ValueError(
                    "Production projects must select a BOM template instead of "
                    "individual components"
                )
            if not self.members:
                raise ValueError("Assign at least one person to a Production project")
        else:
            if not self.members and self.assignee_id is None:
                raise ValueError("Assign an individual to the R&D project")
            if self.assignee_id is None and len(self.members) == 1:
                self.assignee_id = self.members[0].user_id
            elif self.assignee_id is None:
                raise ValueError("R&D projects require a single assignee")
        return self


class BOMAttachRequest(ORMModel):
    bom_id: UUID


class ProjectAllocationLine(ORMModel):
    item_id: UUID
    quantity: int = Field(gt=0, le=1_000_000_000)


class ProjectAllocationRequest(ORMModel):
    units: int | None = Field(
        default=None,
        gt=0,
        le=1_000_000_000,
        validation_alias=AliasChoices("units", "quantity", "quantity_units"),
    )
    lines: list[ProjectAllocationLine] | None = None

    @model_validator(mode="after")
    def validate_allocation(self) -> "ProjectAllocationRequest":
        if self.units is not None and self.lines:
            raise ValueError("Provide either units or explicit BOM lines, not both")
        if self.lines is not None:
            ids = [line.item_id for line in self.lines]
            if not ids:
                raise ValueError("At least one allocation line is required")
            if len(ids) != len(set(ids)):
                raise ValueError("Each inventory item may only appear once in the allocation")
        return self


class StageProgressRequest(ORMModel):
    stage: ProductionStage
    quantity_completed: int = Field(ge=0, le=1_000_000_000)
    note: str | None = Field(default=None, max_length=5000)

    @field_validator("note")
    @classmethod
    def strip_note(cls, value: str | None) -> str | None:
        return value.strip() if value else None


class ProjectUpdate(ORMModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=5000)
    priority: Priority | None = None
    start_date: date | None = None
    end_date: date | None = None

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else value


class ProjectMembersUpdate(ORMModel):
    members: list[ProjectMemberInput] = Field(min_length=1)

    @model_validator(mode="after")
    def unique_members(self) -> "ProjectMembersUpdate":
        ids = [member.user_id for member in self.members]
        if len(ids) != len(set(ids)):
            raise ValueError("A user can only be assigned once per project")
        return self


class ProjectBOMUpdate(ORMModel):
    lines: list[ProjectBOMInput] = Field(
        default_factory=list,
        validation_alias=AliasChoices("lines", "components", "bom"),
    )

    @model_validator(mode="after")
    def unique_lines(self) -> "ProjectBOMUpdate":
        ids = [line.item_id for line in self.lines]
        if len(ids) != len(set(ids)):
            raise ValueError("Each inventory item may only appear once in the BOM")
        return self


class ProjectMemberRead(ORMModel):
    id: UUID
    user: UserSummary
    department: Department | None


class ProjectBOMRead(ORMModel):
    id: UUID
    item: InventoryItemRead
    quantity_required: int
    quantity_allocated: int
    quantity_shortage: int


class ProjectStageRead(ORMModel):
    id: UUID
    project_id: UUID
    stage: ProductionStage
    sequence: int
    department: Department
    quantity_received: int
    quantity_completed: int
    progress_percent: float
    quantity_remaining: int
    is_completed: bool
    completed_at: datetime | None
    created_at: datetime
    updated_at: datetime


class DepartmentProgressRead(ORMModel):
    department: Department
    quantity_received: int = 0
    quantity_completed: int = 0
    progress_percent: float = 0.0
    project_count: int | None = None


class EstimatedCompletionUpdate(ORMModel):
    estimated_completion_date: date | None = None


class ProjectRead(ORMModel):
    id: UUID
    name: str
    description: str | None
    type: ProjectType
    status: ProjectStatus
    priority: Priority
    start_date: date | None
    end_date: date | None
    estimated_completion_date: date | None
    estimated_completion_set_by: UUID | None
    estimated_completion_set_at: datetime | None
    estimated_completion_edited_by_member: bool
    created_by: UUID
    status_changed_at: datetime
    progress_percent: int
    bom_id: UUID | None = None
    quantity: int = 1
    completed_quantity: int = 0
    assignee_id: UUID | None = None
    delay_reason: str | None
    paused_from_status: ProjectStatus | None
    test_result: TestResult | None
    test_note: str | None
    tested_by: UUID | None
    tested_at: datetime | None
    assigned_tester_id: UUID | None
    created_at: datetime
    updated_at: datetime
    creator: UserSummary
    tester: UserSummary | None
    assigned_tester: UserSummary | None
    estimate_setter: UserSummary | None
    bom: BOMSummary | None = None
    assignee: UserSummary | None = None
    members: list[ProjectMemberRead]
    bom_lines: list[ProjectBOMRead]
    stages: list[ProjectStageRead] = Field(default_factory=list)
    department_progress: list[DepartmentProgressRead] = Field(default_factory=list)
    is_inventory_ready: bool
    shortage_count: int
    allocated_units: int = 0
    max_producible_quantity: int = 0
    pending_days: int


class CompleteProjectRequest(ORMModel):
    note: str | None = Field(default=None, max_length=5000)


class ProjectRef(ORMModel):
    id: UUID
    name: str
    status: ProjectStatus
    type: ProjectType
