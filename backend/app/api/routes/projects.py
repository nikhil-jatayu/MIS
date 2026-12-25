from __future__ import annotations

from datetime import date
from uuid import UUID

from fastapi import APIRouter, Query

from app.core.deps import AdminUser, CurrentUser, DatabaseSession, Pagination
from app.core.errors import UnprocessableError
from app.models.enums import Priority, ProductionStage, ProjectStatus, ProjectType
from app.schemas.common import Page
from app.schemas.project import (
    BOMAttachRequest,
    CompleteProjectRequest,
    DepartmentProgressRead,
    EstimatedCompletionUpdate,
    ProjectAllocationRequest,
    ProjectBOMUpdate,
    ProjectCreate,
    ProjectMembersUpdate,
    ProjectRead,
    ProjectStageRead,
    ProjectUpdate,
    StageProgressRequest,
)
from app.services import project_service

router = APIRouter(prefix="/projects", tags=["Projects"])


@router.get("", response_model=Page[ProjectRead])
def list_projects(
    db: DatabaseSession,
    pagination: Pagination,
    user: CurrentUser,
    q: str | None = Query(default=None, max_length=200),
    type: ProjectType | None = None,
    status: ProjectStatus | None = None,
    priority: Priority | None = None,
    deadline_from: date | None = None,
    deadline_to: date | None = None,
    assigned_to_me: bool = False,
    sort: str = Query(default="created_at", max_length=30),
    order: str = Query(default="desc", pattern="^(asc|desc)$"),
) -> Page[ProjectRead]:
    return project_service.list_projects(
        db,
        actor=user,
        page=pagination.page,
        page_size=pagination.page_size,
        q=q,
        project_type=type,
        status=status,
        priority=priority,
        deadline_from=deadline_from,
        deadline_to=deadline_to,
        assigned_to_me=assigned_to_me,
        sort=sort,
        order=order,
    )


@router.post("", response_model=ProjectRead, status_code=201)
def create_project(
    payload: ProjectCreate,
    db: DatabaseSession,
    actor: AdminUser,
) -> ProjectRead:
    project = project_service.create_project(db, actor=actor, payload=payload)
    return ProjectRead.model_validate(project)


@router.get("/department-progress", response_model=list[DepartmentProgressRead])
def department_progress(
    db: DatabaseSession,
    _: CurrentUser,
) -> list[DepartmentProgressRead]:
    return project_service.department_progress(db)


@router.get("/{project_id}", response_model=ProjectRead)
def get_project(
    project_id: UUID,
    db: DatabaseSession,
    _: CurrentUser,
) -> ProjectRead:
    return ProjectRead.model_validate(project_service.get_project(db, project_id))


@router.patch("/{project_id}", response_model=ProjectRead)
def update_project(
    project_id: UUID,
    payload: ProjectUpdate,
    db: DatabaseSession,
    actor: AdminUser,
) -> ProjectRead:
    project = project_service.update_project(
        db, actor=actor, project_id=project_id, payload=payload
    )
    return ProjectRead.model_validate(project)


@router.patch("/{project_id}/estimate", response_model=ProjectRead)
def update_estimate(
    project_id: UUID,
    payload: EstimatedCompletionUpdate,
    db: DatabaseSession,
    actor: CurrentUser,
) -> ProjectRead:
    project = project_service.update_estimated_completion(
        db, actor=actor, project_id=project_id, payload=payload
    )
    return ProjectRead.model_validate(project)


@router.put("/{project_id}/members", response_model=ProjectRead)
def update_members(
    project_id: UUID,
    payload: ProjectMembersUpdate,
    db: DatabaseSession,
    actor: AdminUser,
) -> ProjectRead:
    project = project_service.update_members(
        db, actor=actor, project_id=project_id, payload=payload
    )
    return ProjectRead.model_validate(project)


@router.put("/{project_id}/bom", response_model=ProjectRead)
def update_bom(
    project_id: UUID,
    payload: ProjectBOMUpdate,
    db: DatabaseSession,
    actor: AdminUser,
) -> ProjectRead:
    project = project_service.update_bom(db, actor=actor, project_id=project_id, payload=payload)
    return ProjectRead.model_validate(project)


@router.post("/{project_id}/bom/attach", response_model=ProjectRead)
def attach_bom(
    project_id: UUID,
    payload: BOMAttachRequest,
    db: DatabaseSession,
    actor: AdminUser,
) -> ProjectRead:
    project = project_service.attach_bom(db, actor=actor, project_id=project_id, payload=payload)
    return ProjectRead.model_validate(project)


@router.post("/{project_id}/verify-bom", response_model=ProjectRead)
def verify_bom(
    project_id: UUID,
    db: DatabaseSession,
    actor: AdminUser,
) -> ProjectRead:
    project = project_service.verify_bom(db, actor=actor, project_id=project_id)
    return ProjectRead.model_validate(project)


@router.post("/{project_id}/allocate-inventory", response_model=ProjectRead)
def allocate_project_inventory(
    project_id: UUID,
    db: DatabaseSession,
    actor: CurrentUser,
    payload: ProjectAllocationRequest | None = None,
) -> ProjectRead:
    project = project_service.allocate_project_stock(
        db, actor=actor, project_id=project_id, payload=payload
    )
    return ProjectRead.model_validate(project)


@router.get("/{project_id}/stages", response_model=list[ProjectStageRead])
def list_project_stages(
    project_id: UUID,
    db: DatabaseSession,
    _: CurrentUser,
) -> list[ProjectStageRead]:
    stages = project_service.get_project_stages(db, project_id=project_id)
    return [ProjectStageRead.model_validate(stage) for stage in stages]


@router.post("/{project_id}/stages/{stage}/progress", response_model=ProjectRead)
def record_stage_progress(
    project_id: UUID,
    stage: ProductionStage,
    payload: StageProgressRequest,
    db: DatabaseSession,
    actor: CurrentUser,
) -> ProjectRead:
    if payload.stage != stage:
        raise UnprocessableError(
            "The stage in the request body must match the stage in the URL",
            code="STAGE_MISMATCH",
        )
    project, _ = project_service.record_stage_progress(
        db,
        actor=actor,
        project_id=project_id,
        stage=stage,
        quantity_completed=payload.quantity_completed,
        note=payload.note,
    )
    return ProjectRead.model_validate(project)


@router.post("/{project_id}/stage-progress", response_model=ProjectRead)
def record_stage_progress_alias(
    project_id: UUID,
    payload: StageProgressRequest,
    db: DatabaseSession,
    actor: CurrentUser,
) -> ProjectRead:
    project, _ = project_service.record_stage_progress(
        db,
        actor=actor,
        project_id=project_id,
        stage=payload.stage,
        quantity_completed=payload.quantity_completed,
        note=payload.note,
    )
    return ProjectRead.model_validate(project)


@router.post("/{project_id}/start-production", response_model=ProjectRead)
def start_production(
    project_id: UUID,
    db: DatabaseSession,
    actor: AdminUser,
) -> ProjectRead:
    project = project_service.start_production(db, actor=actor, project_id=project_id)
    return ProjectRead.model_validate(project)


@router.post("/{project_id}/complete", response_model=ProjectRead)
def complete_project(
    project_id: UUID,
    payload: CompleteProjectRequest,
    db: DatabaseSession,
    actor: AdminUser,
) -> ProjectRead:
    project = project_service.complete_project(
        db, actor=actor, project_id=project_id, note=payload.note
    )
    return ProjectRead.model_validate(project)
