from __future__ import annotations

from datetime import date, datetime
from uuid import UUID

from pydantic import ConfigDict, Field

from app.models.enums import AlertType
from app.schemas.common import ORMModel
from app.schemas.project import ProjectRef


class AlertRead(ORMModel):
    id: UUID
    user_id: UUID
    project_id: UUID
    type: AlertType
    message: str
    reply: str | None
    reply_author: str | None
    replied_at: datetime | None
    is_read: bool
    alert_date: date
    created_at: datetime
    project: ProjectRef


class AlertReply(ORMModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    reply: str = Field(min_length=1, max_length=2000)


class UnreadCount(ORMModel):
    unread: int


class AlertRunResult(ORMModel):
    evaluated_projects: int
    standard_projects: int
    escalated_projects: int
    severe_projects: int
    alerts_created: int
    duplicates_skipped: int
    run_at: datetime
