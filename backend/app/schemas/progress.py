from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import Field, field_validator, model_validator

from app.models.enums import ProductionStage
from app.schemas.common import ORMModel
from app.schemas.user import UserSummary


class ProgressLogCreate(ORMModel):
    note: str = Field(min_length=3, max_length=5000)
    progress_percent: int | None = Field(default=None, ge=0, le=100)
    stage: ProductionStage | None = None
    quantity_completed: int | None = Field(default=None, ge=0, le=1_000_000_000)

    @field_validator("note")
    @classmethod
    def strip_note(cls, value: str) -> str:
        return value.strip()

    @model_validator(mode="after")
    def require_measurement(self) -> "ProgressLogCreate":
        if self.stage is not None:
            if self.quantity_completed is None:
                raise ValueError("quantity_completed is required for stage progress")
            return self
        if self.quantity_completed is not None:
            raise ValueError("stage is required when logging quantity progress")
        return self


class ProgressLogRead(ORMModel):
    id: UUID
    project_id: UUID
    user_id: UUID
    note: str
    progress_percent: int | None = None
    stage: ProductionStage | None = None
    quantity_completed: int | None = None
    quantity_received: int | None = None
    created_at: datetime
    user: UserSummary
