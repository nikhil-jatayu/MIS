from __future__ import annotations

from collections import defaultdict
from datetime import UTC, date, datetime
from types import SimpleNamespace
from typing import Any
from uuid import UUID

from sqlalchemy import exists, func, select
from sqlalchemy.orm import Session, selectinload

from app.core.errors import ConflictError, ForbiddenError, NotFoundError, UnprocessableError
from app.core.progress_math import (
    aggregate_department_progress,
    integer_percent,
)
from app.models.bom import BOM
from app.models.enums import (
    ACTIVE_PROJECT_STATUSES,
    OPEN_PURCHASE_STATUSES,
    PRODUCTION_STAGE_ORDER,
    STAGE_DEPARTMENT,
    STAGE_STATUS,
    Department,
    Priority,
    ProductionStage,
    ProjectStatus,
    ProjectType,
    PurchaseRequestStatus,
    TestResult,
    UserRole,
)
from app.models.inventory import InventoryItem
from app.models.progress import ProgressLog
from app.models.project import Project, ProjectBOM, ProjectMember, ProjectStage
from app.models.purchase import PurchaseRequest, PurchaseRequestItem
from app.models.user import User
from app.schemas.common import Page
from app.schemas.project import (
    BOMAttachRequest,
    DepartmentProgressRead,
    EstimatedCompletionUpdate,
    ProjectAllocationRequest,
    ProjectBOMInput,
    ProjectBOMUpdate,
    ProjectCreate,
    ProjectMemberInput,
    ProjectMembersUpdate,
    ProjectRead,
    ProjectUpdate,
)
from app.services import audit_service, bom_service
from app.services.pagination import build_page, paginate

MAX_PROJECT_QUANTITY = 1_000_000_000


def project_load_options() -> tuple:
    return (
        selectinload(Project.creator),
        selectinload(Project.tester),
        selectinload(Project.assigned_tester),
        selectinload(Project.estimate_setter),
        selectinload(Project.assignee),
        selectinload(Project.bom),
        selectinload(Project.members).selectinload(ProjectMember.user),
        selectinload(Project.bom_lines).selectinload(ProjectBOM.item),
        selectinload(Project.stages),
    )


def project_query():
    return select(Project).options(*project_load_options())


def get_project(db: Session, project_id: UUID, *, for_update: bool = False) -> Project:
    statement = (
        project_query().where(Project.id == project_id).execution_options(populate_existing=True)
    )
    if for_update:
        statement = statement.with_for_update()
    project = db.scalar(statement)
    if not project:
        raise NotFoundError("Project not found")
    return project


def snapshot(project: Project) -> dict[str, Any]:
    return {
        "id": str(project.id),
        "name": project.name,
        "description": project.description,
        "type": project.type,
        "status": project.status,
        "priority": project.priority,
        "start_date": project.start_date,
        "end_date": project.end_date,
        "estimated_completion_date": project.estimated_completion_date,
        "estimated_completion_set_by": project.estimated_completion_set_by,
        "estimated_completion_set_at": project.estimated_completion_set_at,
        "progress_percent": project.progress_percent,
        "status_changed_at": project.status_changed_at,
        "delay_reason": project.delay_reason,
        "test_result": project.test_result,
        "test_note": project.test_note,
        "assigned_tester_id": project.assigned_tester_id,
        "bom_id": str(project.bom_id) if project.bom_id else None,
        "quantity": project.quantity,
        "completed_quantity": project.completed_quantity,
        "assignee_id": str(project.assignee_id) if project.assignee_id else None,
        "members": [
            {
                "user_id": str(member.user_id),
                "name": member.user.name,
                "department": member.department,
            }
            for member in project.members
        ],
        "bom": [
            {
                "item_id": str(line.item_id),
                "sku": line.item.sku,
                "quantity_required": line.quantity_required,
                "quantity_allocated": line.quantity_allocated,
            }
            for line in project.bom_lines
        ],
        "stages": [
            {
                "stage": stage.stage,
                "sequence": stage.sequence,
                "department": stage.department,
                "quantity_received": stage.quantity_received,
                "quantity_completed": stage.quantity_completed,
                "completed_at": stage.completed_at,
            }
            for stage in project.stages
        ],
    }


def _validate_members(db: Session, members: list[ProjectMemberInput]) -> dict[UUID, User]:
    user_ids = [member.user_id for member in members]
    if not user_ids:
        return {}
    users = list(
        db.scalars(select(User).where(User.id.in_(user_ids), User.is_active.is_(True))).all()
    )
    user_map = {user.id: user for user in users}
    missing = [str(user_id) for user_id in user_ids if user_id not in user_map]
    if missing:
        raise UnprocessableError(
            "One or more selected users do not exist or are inactive",
            code="INVALID_MEMBERS",
            details=missing,
        )
    return user_map


def _validate_items(db: Session, lines: list[ProjectBOMInput]) -> dict[UUID, InventoryItem]:
    item_ids = [line.item_id for line in lines]
    if not item_ids:
        return {}
    items = list(db.scalars(select(InventoryItem).where(InventoryItem.id.in_(item_ids))).all())
    item_map = {item.id: item for item in items}
    missing = [str(item_id) for item_id in item_ids if item_id not in item_map]
    if missing:
        raise UnprocessableError(
            "One or more BOM inventory items do not exist",
            code="INVALID_BOM_ITEMS",
            details=missing,
        )
    return item_map


def _template_lines(bom: BOM, *, quantity: int) -> list[dict[str, Any]]:
    if not bom.components:
        raise UnprocessableError("The selected BOM has no components", code="BOM_EMPTY")
    lines: list[dict[str, Any]] = []
    for component in bom.components:
        required = int(component.quantity_per_unit) * int(quantity)
        if required > MAX_PROJECT_QUANTITY:
            raise UnprocessableError(
                "Calculated BOM quantity exceeds the supported limit",
                code="BOM_QUANTITY_LIMIT",
            )
        lines.append(
            {
                "item_id": component.item_id,
                "quantity_required": required,
                "bom_component_id": component.id,
            }
        )
    return lines


def _allocate_project(db: Session, *, project: Project, actor: User) -> bool:
    """Reserve available stock for every BOM line. Returns True when fully allocated."""
    lines = sorted(project.bom_lines, key=lambda line: str(line.item_id))
    for line in lines:
        remaining = line.quantity_required - line.quantity_allocated
        if remaining <= 0:
            continue
        item = db.scalar(
            select(InventoryItem)
            .where(InventoryItem.id == line.item_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if not item:
            continue
        allocation = min(remaining, item.quantity_available)
        if allocation <= 0:
            continue
        before_quantity = item.quantity_available
        item.quantity_available -= allocation
        line.quantity_allocated += allocation
        audit_service.record(
            db,
            actor_id=actor.id,
            action="INVENTORY_ALLOCATED",
            entity="inventory_item",
            entity_id=item.id,
            before={"quantity_available": before_quantity},
            after={
                "quantity_available": item.quantity_available,
                "allocated": allocation,
                "project_id": str(project.id),
                "sku": item.sku,
            },
        )
    db.flush()
    return not lines or all(line.quantity_allocated >= line.quantity_required for line in lines)


def _request_state(request: PurchaseRequest) -> dict[str, Any]:
    return {
        "id": str(request.id),
        "project_id": str(request.project_id),
        "status": request.status.value if hasattr(request.status, "value") else request.status,
        "item_id": str(request.item_id) if request.item_id else None,
        "quantity": request.quantity,
        "items": sorted(
            ({"item_id": str(line.item_id), "quantity": line.quantity} for line in request.items),
            key=lambda row: row["item_id"],
        ),
    }


def reconcile_open_requests(db: Session, *, project_ids: set[UUID], actor: User) -> None:
    """Net open purchase requests against current BOM shortages.

    Quantities that are no longer needed are removed (newest/uncommitted requests
    first). Requests with no remaining demand are closed and audited.
    """
    if not project_ids:
        return
    ordered_project_ids = sorted(project_ids, key=str)
    open_requests = list(
        db.scalars(
            select(PurchaseRequest)
            .options(selectinload(PurchaseRequest.items))
            .where(
                PurchaseRequest.project_id.in_(ordered_project_ids),
                PurchaseRequest.status.in_(list(OPEN_PURCHASE_STATUSES)),
            )
            .order_by(PurchaseRequest.created_at.desc(), PurchaseRequest.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).all()
    )
    if not open_requests:
        return

    before_states = {request.id: _request_state(request) for request in open_requests}
    requests_with_item_rows = {request.id for request in open_requests if request.items}
    lines = list(
        db.scalars(
            select(ProjectBOM)
            .where(ProjectBOM.project_id.in_(ordered_project_ids))
            .execution_options(populate_existing=True)
        ).all()
    )
    available_by_item = {
        item.id: int(item.quantity_available or 0)
        for item in db.scalars(
            select(InventoryItem).where(InventoryItem.id.in_({line.item_id for line in lines}))
        ).all()
    }
    shortages = {
        (line.project_id, line.item_id): max(
            line.quantity_required
            - line.quantity_allocated
            - available_by_item.get(line.item_id, 0),
            0,
        )
        for line in lines
    }

    records: dict[
        tuple[UUID, UUID],
        list[tuple[PurchaseRequest, PurchaseRequestItem | None, int]],
    ] = defaultdict(list)
    for request in open_requests:
        if request.items:
            for line in list(request.items):
                records[(request.project_id, line.item_id)].append((request, line, line.quantity))
        elif request.item_id and request.quantity:
            records[(request.project_id, request.item_id)].append((request, None, request.quantity))

    status_rank = {
        PurchaseRequestStatus.PENDING: 0,
        PurchaseRequestStatus.APPROVED: 1,
        PurchaseRequestStatus.ORDERED: 2,
    }
    changed: dict[UUID, PurchaseRequest] = {}
    for key, entries in records.items():
        target_shortage = shortages.get(key, 0)
        total_open = sum(quantity for _, _, quantity in entries)
        excess = max(total_open - target_shortage, 0)
        if excess <= 0:
            continue

        def reduction_order(
            entry: tuple[PurchaseRequest, PurchaseRequestItem | None, int],
        ) -> tuple[int, float, str, str]:
            request, line, _ = entry
            created = request.created_at.timestamp() if request.created_at else 0.0
            return (
                status_rank.get(request.status, 9),
                -created,
                str(line.id) if line is not None else "",
                str(request.id),
            )

        for request, line, quantity in sorted(entries, key=reduction_order):
            if excess <= 0:
                break
            if quantity <= 0:
                continue
            cut = min(quantity, excess)
            new_quantity = quantity - cut
            excess -= cut
            if line is not None:
                if new_quantity <= 0:
                    request.items.remove(line)
                else:
                    line.quantity = new_quantity
            else:
                request.quantity = new_quantity if new_quantity > 0 else None
            changed[request.id] = request

    for request in changed.values():
        has_item_rows = request.id in requests_with_item_rows
        is_closed = (
            len(request.items) == 0
            if has_item_rows
            else not (request.quantity and request.quantity > 0)
        )
        if is_closed:
            request.status = PurchaseRequestStatus.REJECTED
            note = "Automatically closed: remaining shortage was covered by available inventory."
            request.review_note = (
                f"{request.review_note}\n{note}".strip() if request.review_note else note
            )
        audit_service.record(
            db,
            actor_id=actor.id,
            action="AUTO_CLOSED" if is_closed else "AUTO_ADJUSTED",
            entity="purchase_request",
            entity_id=request.id,
            before=before_states.get(request.id),
            after=_request_state(request),
        )
    db.flush()


def sync_project_statuses_after_allocation(
    db: Session,
    *,
    project_ids: set[UUID],
    actor: User,
    audit: bool = True,
) -> None:
    """Advance or restore Production project status after inventory changes."""
    for project_id in sorted(project_ids, key=str):
        project = get_project(db, project_id, for_update=True)
        if project.type != ProjectType.PRODUCTION:
            continue
        before = snapshot(project)
        fully_allocated = bool(project.bom_lines) and all(
            line.quantity_allocated >= line.quantity_required for line in project.bom_lines
        )
        target_status = project.status
        if fully_allocated:
            if project.status == ProjectStatus.AWAITING_DELIVERY:
                paused_status = project.paused_from_status
                if paused_status is not None and paused_status not in {
                    ProjectStatus.PENDING_INVENTORY,
                    ProjectStatus.AWAITING_DELIVERY,
                    ProjectStatus.COMPLETED,
                }:
                    target_status = paused_status
                else:
                    target_status = ProjectStatus.READY_FOR_PRODUCTION
                project.paused_from_status = None
            elif project.status in {
                ProjectStatus.PENDING_INVENTORY,
                ProjectStatus.BOM_VERIFICATION,
                ProjectStatus.BOM_PREPARATION,
            }:
                target_status = ProjectStatus.READY_FOR_PRODUCTION
        elif project.status == ProjectStatus.AWAITING_DELIVERY:
            open_request_count = int(
                db.scalar(
                    select(func.count())
                    .select_from(PurchaseRequest)
                    .where(
                        PurchaseRequest.project_id == project.id,
                        PurchaseRequest.status.in_(list(OPEN_PURCHASE_STATUSES)),
                    )
                )
                or 0
            )
            if open_request_count == 0:
                target_status = ProjectStatus.PENDING_INVENTORY
                project.paused_from_status = None
        elif project.status == ProjectStatus.PENDING_INVENTORY:
            # A paused project resumed to pending inventory (for example by manual
            # allocation while awaiting delivery) should have its pause cleared once
            # no open purchase requests remain.
            open_request_count = int(
                db.scalar(
                    select(func.count())
                    .select_from(PurchaseRequest)
                    .where(
                        PurchaseRequest.project_id == project.id,
                        PurchaseRequest.status.in_(list(OPEN_PURCHASE_STATUSES)),
                    )
                )
                or 0
            )
            if open_request_count == 0 and project.paused_from_status is not None:
                project.paused_from_status = None

        if target_status != project.status:
            project.status = target_status
            project.status_changed_at = datetime.now(UTC)
            db.flush()
            after = snapshot(project)
            if audit:
                audit_service.record(
                    db,
                    actor_id=actor.id,
                    action="STATUS_CHANGED",
                    entity="project",
                    entity_id=project.id,
                    before=before,
                    after=after,
                )
        db.flush()


def _release_project_lines(db: Session, *, project: Project, actor: User) -> None:
    """Return allocated stock to inventory and remove all current project BOM lines."""
    for line in sorted(project.bom_lines, key=lambda row: str(row.item_id)):
        if line.quantity_allocated:
            item = db.scalar(
                select(InventoryItem)
                .where(InventoryItem.id == line.item_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
            if item:
                before_quantity = item.quantity_available
                item.quantity_available += line.quantity_allocated
                audit_service.record(
                    db,
                    actor_id=actor.id,
                    action="INVENTORY_RELEASED",
                    entity="inventory_item",
                    entity_id=item.id,
                    before={"quantity_available": before_quantity},
                    after={
                        "quantity_available": item.quantity_available,
                        "released": line.quantity_allocated,
                        "project_id": str(project.id),
                        "sku": item.sku,
                    },
                )
        db.delete(line)
    db.flush()


def _has_purchase_requests(db: Session, project_id: UUID) -> bool:
    return bool(db.scalar(select(exists().where(PurchaseRequest.project_id == project_id))))


def _set_status(project: Project, status: ProjectStatus) -> None:
    if project.status == status:
        return
    project.status = status
    project.status_changed_at = datetime.now(UTC)


def create_project(db: Session, *, actor: User, payload: ProjectCreate) -> Project:
    is_production = payload.type == ProjectType.PRODUCTION
    users = _validate_members(db, payload.members)
    member_inputs = list(payload.members)
    assignee: User | None = None
    bom: BOM | None = None
    bom_lines: list[dict[str, Any]] = []
    quantity = payload.quantity if payload.quantity is not None else 1
    now = datetime.now(UTC)

    if payload.bom_id is not None:
        bom = bom_service.get_bom(db, payload.bom_id)
        bom_lines = _template_lines(bom, quantity=quantity)

    if is_production:
        if payload.bom_id is not None:
            initial_status = ProjectStatus.PENDING_INVENTORY
        else:
            initial_status = ProjectStatus.BOM_PREPARATION
    else:
        if payload.assignee_id is None:
            raise UnprocessableError("R&D projects require an assignee", code="ASSIGNEE_REQUIRED")
        assignee = db.scalar(
            select(User).where(User.id == payload.assignee_id, User.is_active.is_(True))
        )
        if not assignee:
            raise UnprocessableError(
                "The selected R&D assignee does not exist or is inactive",
                code="INVALID_ASSIGNEE",
            )
        if assignee.id not in users:
            users[assignee.id] = assignee
            member_inputs.append(
                ProjectMemberInput(user_id=assignee.id, department=assignee.department)
            )
        if payload.components:
            _validate_items(db, payload.components)
            seen_item_ids = {line["item_id"] for line in bom_lines}
            for component in payload.components:
                if component.item_id in seen_item_ids:
                    raise UnprocessableError(
                        "Each inventory item may only appear once in the project BOM",
                        code="DUPLICATE_BOM_ITEMS",
                    )
                seen_item_ids.add(component.item_id)
                bom_lines.append(
                    {
                        "item_id": component.item_id,
                        "quantity_required": component.quantity_required,
                        "bom_component_id": None,
                    }
                )
        initial_status = ProjectStatus.IN_PROGRESS

    project = Project(
        name=payload.name,
        description=payload.description,
        type=payload.type,
        status=initial_status,
        priority=payload.priority,
        start_date=payload.start_date,
        end_date=payload.end_date,
        estimated_completion_date=payload.estimated_completion_date,
        estimated_completion_set_by=actor.id if payload.estimated_completion_date else None,
        estimated_completion_set_at=(
            datetime.now(UTC) if payload.estimated_completion_date else None
        ),
        created_by=actor.id,
        status_changed_at=now,
        progress_percent=0,
        bom_id=bom.id if bom else None,
        quantity=quantity,
        completed_quantity=0,
        assignee_id=assignee.id if assignee else None,
    )
    db.add(project)
    db.flush()

    for member in member_inputs:
        db.add(
            ProjectMember(
                project_id=project.id,
                user_id=member.user_id,
                department=users[member.user_id].department,
            )
        )
    for line in bom_lines:
        db.add(
            ProjectBOM(
                project_id=project.id,
                item_id=line["item_id"],
                quantity_required=line["quantity_required"],
                quantity_allocated=0,
                bom_component_id=line["bom_component_id"],
            )
        )
    db.flush()
    project = get_project(db, project.id)

    if not is_production and bom_lines:
        _allocate_project(db, project=project, actor=actor)

    db.flush()
    project = get_project(db, project.id)
    audit_service.record(
        db,
        actor_id=actor.id,
        action="CREATE",
        entity="project",
        entity_id=project.id,
        after=snapshot(project),
    )
    db.commit()
    return get_project(db, project.id)


def list_projects(
    db: Session,
    *,
    actor: User,
    page: int,
    page_size: int,
    q: str | None = None,
    project_type: ProjectType | None = None,
    status: ProjectStatus | None = None,
    priority: Priority | None = None,
    deadline_from: date | None = None,
    deadline_to: date | None = None,
    assigned_to_me: bool = False,
    sort: str = "created_at",
    order: str = "desc",
) -> Page[ProjectRead]:
    statement = project_query()
    if q:
        pattern = f"%{q.strip().lower()}%"
        statement = statement.where(
            func.lower(Project.name).like(pattern)
            | func.lower(func.coalesce(Project.description, "")).like(pattern)
        )
    if project_type:
        statement = statement.where(Project.type == project_type)
    if status:
        statement = statement.where(Project.status == status)
    if priority:
        statement = statement.where(Project.priority == priority)
    if deadline_from:
        statement = statement.where(Project.end_date >= deadline_from)
    if deadline_to:
        statement = statement.where(Project.end_date <= deadline_to)
    if assigned_to_me:
        statement = statement.where(
            Project.members.any(ProjectMember.user_id == actor.id)
            | (Project.assignee_id == actor.id)
        )

    sort_columns = {
        "created_at": Project.created_at,
        "updated_at": Project.updated_at,
        "name": Project.name,
        "end_date": Project.end_date,
        "deadline": Project.end_date,
        "priority": Project.priority,
        "status": Project.status,
        "progress_percent": Project.progress_percent,
        "start_date": Project.start_date,
    }
    sort_column = sort_columns.get(sort, Project.created_at)
    statement = statement.order_by(sort_column.desc() if order == "desc" else sort_column.asc())
    items, total = paginate(db, statement, page=page, page_size=page_size)
    return build_page(
        [ProjectRead.model_validate(project) for project in items], total, page, page_size
    )


def update_project(
    db: Session, *, actor: User, project_id: UUID, payload: ProjectUpdate
) -> Project:
    project = get_project(db, project_id)
    before = snapshot(project)
    updates = payload.model_dump(exclude_unset=True)

    new_start = updates.get("start_date", project.start_date)
    new_end = updates.get("end_date", project.end_date)
    if new_start and new_end and new_end < new_start:
        raise UnprocessableError("End date must be on or after the start date")

    new_estimate = project.estimated_completion_date
    if new_start and new_estimate and new_estimate < new_start:
        raise UnprocessableError("Estimated completion date must be on or after the start date")

    deadline_changed = "end_date" in updates and updates["end_date"] != project.end_date
    for field, value in updates.items():
        setattr(project, field, value)
    db.flush()
    project = get_project(db, project_id)
    after = snapshot(project)
    if before != after:
        audit_service.record(
            db,
            actor_id=actor.id,
            action="DEADLINE_CHANGED" if deadline_changed else "UPDATE",
            entity="project",
            entity_id=project.id,
            before=before,
            after=after,
        )
    db.commit()
    return get_project(db, project_id)


def update_estimated_completion(
    db: Session, *, actor: User, project_id: UUID, payload: EstimatedCompletionUpdate
) -> Project:
    """Set the estimate once from the team, or any time by an Admin/Super Admin."""
    project = get_project(db, project_id, for_update=True)
    is_admin = actor.role in {UserRole.ADMIN, UserRole.SUPER_ADMIN}
    is_assigned = any(member.user_id == actor.id for member in project.members)
    if not (is_admin or is_assigned):
        raise ForbiddenError(
            "Only assigned team members or admins can update the estimated completion date"
        )

    estimated = payload.estimated_completion_date
    if estimated and project.start_date and estimated < project.start_date:
        raise UnprocessableError("Estimated completion date must be on or after the start date")
    if not is_admin and project.estimated_completion_edited_by_member:
        raise ConflictError(
            "The estimated completion date has already been updated by the team",
            code="ESTIMATE_LOCKED",
        )
    if estimated == project.estimated_completion_date:
        return project

    before = snapshot(project)
    project.estimated_completion_date = estimated
    project.estimated_completion_set_by = actor.id
    project.estimated_completion_set_at = datetime.now(UTC)
    if not is_admin:
        project.estimated_completion_edited_by_member = True
    db.flush()
    project = get_project(db, project_id)
    audit_service.record(
        db,
        actor_id=actor.id,
        action="ESTIMATE_CHANGED",
        entity="project",
        entity_id=project.id,
        before=before,
        after=snapshot(project),
    )
    db.commit()
    return get_project(db, project_id)


def update_members(
    db: Session, *, actor: User, project_id: UUID, payload: ProjectMembersUpdate
) -> Project:
    project = get_project(db, project_id)
    users = _validate_members(db, payload.members)
    before = snapshot(project)
    retained_member_ids = {member.user_id for member in payload.members}
    if (
        project.type == ProjectType.RND
        and project.assignee_id is not None
        and project.assignee_id not in retained_member_ids
    ):
        raise UnprocessableError(
            "The assigned R&D person must remain a project member",
            code="ASSIGNEE_REQUIRED",
        )
    if (
        project.assigned_tester_id is not None
        and project.assigned_tester_id not in retained_member_ids
    ):
        project.assigned_tester_id = None

    project.members.clear()
    db.flush()
    for member in payload.members:
        db.add(
            ProjectMember(
                project_id=project.id,
                user_id=member.user_id,
                department=users[member.user_id].department,
            )
        )
    db.flush()
    project = get_project(db, project_id)
    after = snapshot(project)
    if before != after:
        audit_service.record(
            db,
            actor_id=actor.id,
            action="MEMBERS_CHANGED",
            entity="project",
            entity_id=project.id,
            before=before,
            after=after,
        )
    db.commit()
    return get_project(db, project_id)


def update_bom(db: Session, *, actor: User, project_id: UUID, payload: ProjectBOMUpdate) -> Project:
    project = get_project(db, project_id, for_update=True)
    is_production = project.type == ProjectType.PRODUCTION
    if is_production:
        if project.status not in {
            ProjectStatus.BOM_VERIFICATION,
            ProjectStatus.BOM_PREPARATION,
            ProjectStatus.PENDING_INVENTORY,
        }:
            raise ConflictError(
                "The BOM can only be changed while the project is pending inventory",
                code="BOM_LOCKED",
            )
        if _has_purchase_requests(db, project.id):
            raise ConflictError(
                "The BOM cannot be changed after purchase requests have been raised",
                code="BOM_LOCKED",
            )
    elif project.status == ProjectStatus.COMPLETED:
        raise ConflictError("Completed projects are read-only", code="PROJECT_COMPLETED")

    _validate_items(db, payload.lines)
    before = snapshot(project)
    _release_project_lines(db, project=project, actor=actor)
    for line in payload.lines:
        db.add(
            ProjectBOM(
                project_id=project.id,
                item_id=line.item_id,
                quantity_required=line.quantity_required,
                quantity_allocated=0,
            )
        )
    db.flush()
    project = get_project(db, project.id)
    if is_production:
        if payload.lines:
            _set_status(project, ProjectStatus.PENDING_INVENTORY)
        else:
            _set_status(project, ProjectStatus.BOM_PREPARATION)
    elif payload.lines:
        _allocate_project(db, project=project, actor=actor)
    reconcile_open_requests(db, project_ids={project.id}, actor=actor)
    db.flush()
    project = get_project(db, project.id)
    audit_service.record(
        db,
        actor_id=actor.id,
        action="BOM_CHANGED",
        entity="project",
        entity_id=project.id,
        before=before,
        after=snapshot(project),
    )
    db.commit()
    return get_project(db, project.id)


def attach_bom(db: Session, *, actor: User, project_id: UUID, payload: BOMAttachRequest) -> Project:
    project = get_project(db, project_id, for_update=True)
    bom = bom_service.get_bom(db, payload.bom_id)
    lines = _template_lines(bom, quantity=project.quantity or 1)
    is_production = project.type == ProjectType.PRODUCTION
    if is_production:
        if project.status not in {
            ProjectStatus.BOM_VERIFICATION,
            ProjectStatus.BOM_PREPARATION,
            ProjectStatus.PENDING_INVENTORY,
        }:
            raise ConflictError(
                "A BOM can only be attached before production starts", code="BOM_LOCKED"
            )
        if project.bom_id is not None:
            raise ConflictError(
                "A BOM is already attached to this project", code="BOM_ALREADY_ATTACHED"
            )
        if _has_purchase_requests(db, project.id):
            raise ConflictError(
                "The BOM cannot be changed after purchase requests have been raised",
                code="BOM_LOCKED",
            )
    else:
        if project.status == ProjectStatus.COMPLETED:
            raise ConflictError("Completed projects are read-only", code="PROJECT_COMPLETED")
        if project.bom_id is not None:
            raise ConflictError(
                "A BOM is already attached to this project", code="BOM_ALREADY_ATTACHED"
            )
        existing_item_ids = {line.item_id for line in project.bom_lines}
        if any(line["item_id"] in existing_item_ids for line in lines):
            raise UnprocessableError(
                "The selected BOM contains an item already present in the project",
                code="DUPLICATE_BOM_ITEMS",
            )

    before = snapshot(project)
    if is_production:
        _release_project_lines(db, project=project, actor=actor)
    for line in lines:
        db.add(
            ProjectBOM(
                project_id=project.id,
                item_id=line["item_id"],
                quantity_required=line["quantity_required"],
                quantity_allocated=0,
                bom_component_id=line["bom_component_id"],
            )
        )
    project.bom_id = bom.id
    db.flush()
    project = get_project(db, project.id)
    if is_production:
        _set_status(project, ProjectStatus.PENDING_INVENTORY)
    else:
        _allocate_project(db, project=project, actor=actor)
    reconcile_open_requests(db, project_ids={project.id}, actor=actor)
    db.flush()
    project = get_project(db, project.id)
    audit_service.record(
        db,
        actor_id=actor.id,
        action="BOM_ATTACHED",
        entity="project",
        entity_id=project.id,
        before=before,
        after=snapshot(project),
    )
    db.commit()
    return get_project(db, project_id)


def verify_bom(db: Session, *, actor: User, project_id: UUID) -> Project:
    project = get_project(db, project_id, for_update=True)
    if project.type != ProjectType.PRODUCTION:
        raise UnprocessableError(
            "BOM verification applies to Production projects only",
            code="NOT_PRODUCTION_PROJECT",
        )
    if project.status not in {
        ProjectStatus.BOM_VERIFICATION,
        ProjectStatus.BOM_PREPARATION,
        ProjectStatus.PENDING_INVENTORY,
    }:
        raise ConflictError(
            "Project is not awaiting BOM verification",
            code="INVALID_STATUS_TRANSITION",
        )
    before = snapshot(project)
    if not project.bom_lines:
        _set_status(project, ProjectStatus.BOM_PREPARATION)
    else:
        _set_status(project, ProjectStatus.PENDING_INVENTORY)
    db.flush()
    project = get_project(db, project.id)
    audit_service.record(
        db,
        actor_id=actor.id,
        action="BOM_VERIFIED",
        entity="project",
        entity_id=project.id,
        before=before,
        after=snapshot(project),
    )
    db.commit()
    return get_project(db, project_id)


def ensure_project_action_access(db: Session, project: Project, user: User) -> None:
    """Admins can act on any project; Users only on projects they are assigned to."""
    if user.role in {UserRole.ADMIN, UserRole.SUPER_ADMIN}:
        return
    if project.type == ProjectType.RND and project.assignee_id == user.id:
        return
    if not any(member.user_id == user.id for member in project.members):
        raise ForbiddenError("You are not assigned to this project")


def ensure_stage_progress_access(project: Project, user: User, stage: ProductionStage) -> None:
    """Department users may log their own department's stages on any project."""
    if user.role in {UserRole.ADMIN, UserRole.SUPER_ADMIN}:
        return
    if user.department and user.department == STAGE_DEPARTMENT[stage]:
        return
    if not any(member.user_id == user.id for member in project.members):
        raise ForbiddenError(
            "Only project members or the responsible department can update this stage"
        )


def ensure_store_action_access(project: Project, user: User) -> None:
    """Store department users are allowed to run inventory actions for any project."""
    if user.department == Department.STORE:
        return
    if user.role in {UserRole.ADMIN, UserRole.SUPER_ADMIN}:
        return
    if project.type == ProjectType.RND and project.assignee_id == user.id:
        return
    if not any(member.user_id == user.id for member in project.members):
        raise ForbiddenError("You are not assigned to this project")


def ensure_allocation_access(user: User) -> None:
    """Only Store personnel and Admins may manually allocate inventory to BOMs."""
    if user.department == Department.STORE:
        return
    if user.role in {UserRole.ADMIN, UserRole.SUPER_ADMIN}:
        return
    raise ForbiddenError("Only Store personnel or Admins can allocate inventory")


ALLOCATABLE_PROJECT_STATUSES = {
    ProjectStatus.PENDING_INVENTORY,
    ProjectStatus.AWAITING_DELIVERY,
    ProjectStatus.IN_PRODUCTION,
    ProjectStatus.TESTING,
    ProjectStatus.QUALITY,
    ProjectStatus.DISPATCH,
    ProjectStatus.IN_TESTING,
    ProjectStatus.ASSEMBLY,
    ProjectStatus.FINAL_TESTING,
    ProjectStatus.PACKAGING,
}


def _allocate_for_units(
    db: Session,
    *,
    project: Project,
    actor: User,
    target_units: int,
) -> list[tuple[ProjectBOM, InventoryItem, int, int]]:
    """Allocate proportional stock for ``target_units`` across every BOM line.

    Returns ``(line, item, additional_allocation, quantity_available_before)`` rows
    for audit recording. Allocation never exceeds a line's remaining requirement or
    the item's free stock.
    """
    allocations: list[tuple[ProjectBOM, InventoryItem, int, int]] = []
    for line in sorted(project.bom_lines, key=lambda row: str(row.item_id)):
        if target_units <= 0:
            break
        remaining = line.quantity_required - line.quantity_allocated
        if remaining <= 0:
            continue
        item = db.scalar(
            select(InventoryItem)
            .where(InventoryItem.id == line.item_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if not item:
            continue
        needed_total = (line.quantity_required * target_units) // project.quantity
        additional = max(needed_total - line.quantity_allocated, 0)
        if additional <= 0:
            continue
        allocation = min(additional, item.quantity_available)
        if allocation <= 0:
            continue
        before_quantity = item.quantity_available
        item.quantity_available -= allocation
        line.quantity_allocated += allocation
        allocations.append((line, item, allocation, before_quantity))
    return allocations


def _sync_stages_for_additional_allocation(project: Project) -> None:
    """Extend an already-started production flow when more units are allocated."""
    if not project.stages:
        return
    store_stage = next(
        (row for row in project.stages if row.stage == ProductionStage.STORE),
        None,
    )
    if store_stage is None:
        return
    target_received = min(project.allocated_units, project.quantity)
    if target_received <= store_stage.quantity_received:
        return
    store_stage.quantity_received = target_received
    if store_stage.quantity_completed < store_stage.quantity_received:
        store_stage.completed_at = None
    stages = sorted(project.stages, key=lambda row: row.sequence)
    earliest_incomplete = next((row for row in stages if not row.is_completed), None)
    if earliest_incomplete is not None:
        _set_status(project, STAGE_STATUS[earliest_incomplete.stage])
    elif project.completed_quantity < project.quantity:
        _set_status(project, ProjectStatus.DISPATCH)


def allocate_project_stock(
    db: Session,
    *,
    actor: User,
    project_id: UUID,
    payload: ProjectAllocationRequest | None = None,
) -> Project:
    """Manually reserve available stock for a Production project.

    Only Store department users or Admins may allocate. Allocation is explicit and
    never automatic:

    * With no body (or ``units`` only): allocate the maximum producible quantity
      based on the limiting component across allocated + free stock.
    * With ``units``: allocate proportionally for that many units, capped at what
      stock can cover.
    * With explicit ``lines``: allocate the requested quantity per BOM line, capped
      by remaining requirement and free stock.

    Partial allocation leaves the project in ``PENDING_INVENTORY``; full allocation
    advances it to ``READY_FOR_PRODUCTION``. Additional allocation is also allowed
    while production is in progress, extending the Store stage capacity so the
    remaining batch can be produced after the project was started partially.
    """
    project = get_project(db, project_id, for_update=True)
    if project.type != ProjectType.PRODUCTION:
        raise UnprocessableError(
            "Stock allocation applies to Production projects only",
            code="NOT_PRODUCTION_PROJECT",
        )
    ensure_allocation_access(actor)
    if project.status == ProjectStatus.COMPLETED:
        raise ConflictError("Completed projects are read-only", code="PROJECT_COMPLETED")
    if project.status not in ALLOCATABLE_PROJECT_STATUSES:
        raise ConflictError(
            "Project must be pending inventory, awaiting delivery, or in production "
            "before stock can be allocated",
            code="INVALID_STATUS_TRANSITION",
        )
    if not project.bom_lines:
        raise UnprocessableError("Add BOM lines before allocating stock", code="BOM_EMPTY")

    explicit_lines = payload is not None and payload.lines
    if explicit_lines:
        bom_by_item = {line.item_id: line for line in project.bom_lines}
        for line in payload.lines:
            if line.item_id not in bom_by_item:
                raise UnprocessableError(
                    "The selected item is not part of this project's BOM",
                    code="ITEM_NOT_IN_BOM",
                )
    else:
        if payload is not None and payload.units is not None:
            target_units = min(payload.units, project.max_producible_quantity)
        else:
            target_units = project.max_producible_quantity
        if target_units <= 0:
            raise ConflictError(
                "No allocatable stock for this project's BOM",
                code="NO_ALLOCATABLE_STOCK",
            )

    before = snapshot(project)
    allocation_rows: list[tuple[ProjectBOM, InventoryItem, int, int]] = []

    if explicit_lines:
        for line in sorted(project.bom_lines, key=lambda row: str(row.item_id)):
            requested = next(
                (pl.quantity for pl in payload.lines if pl.item_id == line.item_id),
                None,
            )
            if requested is None:
                continue
            remaining = line.quantity_required - line.quantity_allocated
            if remaining <= 0:
                continue
            item = db.scalar(
                select(InventoryItem)
                .where(InventoryItem.id == line.item_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
            if not item:
                continue
            allocation = min(requested, remaining, item.quantity_available)
            if allocation <= 0:
                continue
            before_quantity = item.quantity_available
            item.quantity_available -= allocation
            line.quantity_allocated += allocation
            allocation_rows.append((line, item, allocation, before_quantity))
    else:
        allocation_rows = _allocate_for_units(
            db, project=project, actor=actor, target_units=target_units
        )

    db.flush()
    project = get_project(db, project.id)
    reconcile_open_requests(db, project_ids={project.id}, actor=actor)
    allocated_units = project.allocated_units
    if project.stages:
        _sync_stages_for_additional_allocation(project)
    else:
        project.paused_from_status = None
        _set_status(
            project,
            ProjectStatus.READY_FOR_PRODUCTION
            if allocated_units >= project.quantity
            else ProjectStatus.PENDING_INVENTORY,
        )
    db.flush()
    project = get_project(db, project.id)
    after = snapshot(project)

    for line, item, allocation, before_quantity in allocation_rows:
        audit_service.record(
            db,
            actor_id=actor.id,
            action="INVENTORY_ALLOCATED",
            entity="inventory_item",
            entity_id=line.item_id,
            before={"quantity_available": before_quantity},
            after={
                "quantity_available": item.quantity_available,
                "allocated": allocation,
                "project_id": str(project.id),
                "sku": item.sku,
            },
        )
    if before != after:
        audit_service.record(
            db,
            actor_id=actor.id,
            action=(
                "STATUS_CHANGED"
                if before.get("status") != after.get("status")
                else "STOCK_ALLOCATED"
            ),
            entity="project",
            entity_id=project.id,
            before=before,
            after=after,
        )
    db.commit()
    return get_project(db, project.id)


def is_project_member(project: Project, user_id: UUID) -> bool:
    if project.type == ProjectType.RND and project.assignee_id == user_id:
        return True
    return any(member.user_id == user_id for member in project.members)


def start_production(db: Session, *, actor: User, project_id: UUID) -> Project:
    project = get_project(db, project_id, for_update=True)
    if project.type != ProjectType.PRODUCTION:
        raise UnprocessableError(
            "Only Production projects can start production", code="NOT_PRODUCTION_PROJECT"
        )
    if project.status not in {
        ProjectStatus.PENDING_INVENTORY,
        ProjectStatus.READY_FOR_PRODUCTION,
    }:
        raise ConflictError(
            "Project must be pending inventory or ready for production before production can start",
            code="INVALID_STATUS_TRANSITION",
        )
    allocated_units = project.allocated_units
    if allocated_units <= 0:
        raise ConflictError(
            "No BOM components are allocated; allocate stock before starting production",
            code="INVENTORY_NOT_READY",
        )
    before = snapshot(project)
    now = datetime.now(UTC)
    if not project.stages:
        for sequence, stage in enumerate(PRODUCTION_STAGE_ORDER, start=1):
            db.add(
                ProjectStage(
                    project_id=project.id,
                    stage=stage,
                    sequence=sequence,
                    department=STAGE_DEPARTMENT[stage],
                    # Partial production produces a batch of allocated units, not
                    # necessarily the whole project quantity.
                    quantity_received=(allocated_units if stage == ProductionStage.STORE else 0),
                    quantity_completed=0,
                )
            )
    project.status = ProjectStatus.IN_PRODUCTION
    project.status_changed_at = now
    project.paused_from_status = None
    project.delay_reason = None
    db.flush()
    project = get_project(db, project_id)
    audit_service.record(
        db,
        actor_id=actor.id,
        action="STATUS_CHANGED",
        entity="project",
        entity_id=project.id,
        before=before,
        after=snapshot(project),
    )
    db.commit()
    return get_project(db, project_id)


def get_project_stages(db: Session, *, project_id: UUID) -> list[ProjectStage]:
    project = get_project(db, project_id)
    return sorted(project.stages, key=lambda stage: stage.sequence)


def record_stage_progress(
    db: Session,
    *,
    actor: User,
    project_id: UUID,
    stage: ProductionStage,
    quantity_completed: int,
    note: str | None = None,
) -> tuple[Project, ProgressLog]:
    # Pydantic's use_enum_values delivers payload enums as plain strings.
    stage = ProductionStage(stage)

    project = get_project(db, project_id, for_update=True)
    if project.type != ProjectType.PRODUCTION:
        raise UnprocessableError(
            "Stage progress is available for Production projects only",
            code="STAGE_NOT_SUPPORTED",
        )
    ensure_stage_progress_access(project, actor, stage)
    if project.status == ProjectStatus.COMPLETED:
        raise ConflictError("Completed projects are read-only", code="PROJECT_COMPLETED")
    if not project.stages:
        raise ConflictError(
            "Production has not been started for this project",
            code="PRODUCTION_NOT_STARTED",
        )
    stages = sorted(project.stages, key=lambda row: row.sequence)
    target = next((row for row in stages if row.stage == stage), None)
    if target is None:
        raise NotFoundError("Project stage not found")
    if quantity_completed < target.quantity_completed:
        raise UnprocessableError(
            f"Stage progress cannot decrease below {target.quantity_completed}",
            code="PROGRESS_DECREASE",
        )
    if quantity_completed > target.quantity_received:
        raise UnprocessableError(
            f"Completed quantity cannot exceed the received quantity of {target.quantity_received}",
            code="QUANTITY_EXCEEDS_RECEIVED",
        )

    before = snapshot(project)
    now = datetime.now(UTC)
    received_for_log = target.quantity_received
    target.quantity_completed = quantity_completed
    target_index = stages.index(target)
    for index in range(target_index, len(stages) - 1):
        current_stage = stages[index]
        next_stage = stages[index + 1]
        next_stage.quantity_received = current_stage.quantity_completed
        if next_stage.quantity_completed > next_stage.quantity_received:
            next_stage.quantity_completed = next_stage.quantity_received
    for row in stages:
        if row.quantity_received > 0 and row.quantity_completed >= row.quantity_received:
            if row.completed_at is None:
                row.completed_at = now
        else:
            row.completed_at = None

    dispatch = next((row for row in stages if row.stage == ProductionStage.DISPATCH), stages[-1])
    project.completed_quantity = int(dispatch.quantity_completed)
    project.progress_percent = integer_percent(project.completed_quantity, project.quantity)
    earliest_incomplete = next((row for row in stages if not row.is_completed), None)
    if earliest_incomplete is None:
        # All stages finished for the current batch. Only mark the whole project
        # COMPLETED when every unit is done; a partial batch leaves it at DISPATCH
        # so the remaining units can be produced later.
        if project.completed_quantity >= project.quantity:
            project.completed_quantity = project.quantity
            project.progress_percent = 100
            final_status = ProjectStatus.COMPLETED
        else:
            final_status = ProjectStatus.DISPATCH
    else:
        final_status = STAGE_STATUS[earliest_incomplete.stage]
    _set_status(project, final_status)

    log = ProgressLog(
        project_id=project.id,
        user_id=actor.id,
        note=note
        or (
            f"{stage.value.replace('_', ' ').title()} completed "
            f"{quantity_completed} of {received_for_log}"
        ),
        progress_percent=integer_percent(quantity_completed, received_for_log),
        stage=stage,
        quantity_completed=quantity_completed,
        quantity_received=received_for_log,
    )
    db.add(log)
    db.flush()
    project = get_project(db, project_id)
    after = snapshot(project)
    audit_service.record(
        db,
        actor_id=actor.id,
        action="CREATE",
        entity="progress_log",
        entity_id=log.id,
        after={
            "project_id": str(project.id),
            "stage": stage.value,
            "quantity_completed": quantity_completed,
            "quantity_received": received_for_log,
            "progress_percent": log.progress_percent,
            "note": log.note,
        },
    )
    if before != after:
        audit_service.record(
            db,
            actor_id=actor.id,
            action=(
                "STATUS_CHANGED"
                if before.get("status") != after.get("status")
                else "STAGE_PROGRESS"
            ),
            entity="project",
            entity_id=project.id,
            before=before,
            after=after,
        )
    db.commit()
    return get_project(db, project_id), log


def department_progress(db: Session) -> list[DepartmentProgressRead]:
    rows = db.execute(
        select(
            ProjectStage.project_id,
            ProjectStage.department,
            ProjectStage.quantity_received,
            ProjectStage.quantity_completed,
        )
        .join(Project, Project.id == ProjectStage.project_id)
        .where(Project.status.in_(list(ACTIVE_PROJECT_STATUSES)))
    ).all()
    stage_like = [
        SimpleNamespace(
            department=row.department,
            quantity_received=int(row.quantity_received or 0),
            quantity_completed=int(row.quantity_completed or 0),
        )
        for row in rows
    ]
    aggregated = aggregate_department_progress(stage_like)
    projects_by_department: dict[Any, set[UUID]] = defaultdict(set)
    for row in rows:
        projects_by_department[row.department].add(row.project_id)
    results: list[DepartmentProgressRead] = []
    for row in aggregated:
        department = row["department"]
        matching_key = next(
            (key for key in projects_by_department if getattr(key, "value", key) == department),
            department,
        )
        results.append(
            DepartmentProgressRead(
                department=department,
                quantity_received=int(row["quantity_received"]),
                quantity_completed=int(row["quantity_completed"]),
                progress_percent=float(row["progress_percent"]),
                project_count=len(projects_by_department.get(matching_key, set())),
            )
        )
    return results


def _append_note(existing: str | None, note: str) -> str:
    return f"{existing or ''}\n{note}".strip()


def complete_project(db: Session, *, actor: User, project_id: UUID, note: str | None) -> Project:
    project = get_project(db, project_id, for_update=True)
    if project.status == ProjectStatus.COMPLETED:
        raise ConflictError("Project is already completed", code="INVALID_STATUS_TRANSITION")
    if project.type == ProjectType.RND:
        if project.status != ProjectStatus.IN_PROGRESS:
            raise ConflictError(
                "Only in-progress R&D projects can be completed",
                code="INVALID_STATUS_TRANSITION",
            )
    elif project.status == ProjectStatus.IN_TESTING:
        if project.test_result != TestResult.PASS:
            raise ConflictError(
                "The assigned tester must mark the project as passed before sign-off",
                code="TEST_NOT_PASSED",
            )
    elif (
        project.status == ProjectStatus.TESTING
        and not project.stages
        and project.test_result == TestResult.PASS
    ):
        pass
    elif project.status == ProjectStatus.DISPATCH:
        if project.stages:
            dispatch = next(
                (row for row in project.stages if row.stage == ProductionStage.DISPATCH),
                None,
            )
            if dispatch is None or not dispatch.is_completed:
                raise ConflictError(
                    "Dispatch must be complete before project sign-off",
                    code="INVALID_STATUS_TRANSITION",
                )
            if project.completed_quantity < project.quantity:
                raise ConflictError(
                    "All project units must be completed before sign-off",
                    code="INVALID_STATUS_TRANSITION",
                )
        elif project.completed_quantity < project.quantity:
            raise ConflictError(
                "All project units must be completed before sign-off",
                code="INVALID_STATUS_TRANSITION",
            )
    else:
        raise ConflictError(
            "Project must be in dispatch or legacy testing sign-off state "
            "before it can be completed",
            code="INVALID_STATUS_TRANSITION",
        )

    before = snapshot(project)
    project.status = ProjectStatus.COMPLETED
    project.progress_percent = 100
    if project.type == ProjectType.PRODUCTION:
        project.completed_quantity = project.quantity
    project.status_changed_at = datetime.now(UTC)
    if note:
        project.test_note = _append_note(project.test_note, f"Sign-off: {note}")
    db.flush()
    project = get_project(db, project_id)
    audit_service.record(
        db,
        actor_id=actor.id,
        action="STATUS_CHANGED",
        entity="project",
        entity_id=project.id,
        before=before,
        after=snapshot(project),
    )
    db.commit()
    return get_project(db, project_id)


def project_counts(db: Session, *, actor: User | None = None) -> dict[str, int]:
    statement = select(Project.status, func.count(Project.id)).group_by(Project.status)
    rows = dict(db.execute(statement).all())
    result = {
        "total": sum(rows.values()),
        "completed": rows.get(ProjectStatus.COMPLETED, 0),
        "active": sum(count for status, count in rows.items() if status in ACTIVE_PROJECT_STATUSES),
    }
    for status in ProjectStatus:
        result[status.value.lower()] = rows.get(status, 0)
    return result
