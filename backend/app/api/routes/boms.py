from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, File, Form, Query, UploadFile

from app.core.deps import AdminUser, CurrentUser, DatabaseSession, Pagination
from app.schemas.bom import (
    BOMComponentInput,
    BOMComponentUpdate,
    BOMCreate,
    BOMHistoryEntryRead,
    BOMImportConfirm,
    BOMImportPreviewRead,
    BOMRead,
    BOMUpdate,
)
from app.schemas.common import MessageResponse, Page
from app.services import bom_service

router = APIRouter(prefix="/boms", tags=["BOMs"])


@router.get("", response_model=Page[BOMRead])
def list_boms(
    db: DatabaseSession,
    pagination: Pagination,
    _: CurrentUser,
    q: str | None = Query(default=None, max_length=200),
    sort: str = Query(default="name", max_length=30),
    order: str = Query(default="asc", pattern="^(asc|desc)$"),
) -> Page[BOMRead]:
    return bom_service.list_boms(
        db,
        page=pagination.page,
        page_size=pagination.page_size,
        q=q,
        sort=sort,
        order=order,
    )


@router.post("", response_model=BOMRead, status_code=201)
def create_bom(
    payload: BOMCreate,
    db: DatabaseSession,
    actor: AdminUser,
) -> BOMRead:
    return BOMRead.model_validate(bom_service.create_bom(db, actor=actor, payload=payload))


@router.post("/import", response_model=BOMRead, status_code=201)
def import_bom(
    db: DatabaseSession,
    actor: AdminUser,
    file: UploadFile = File(...),
    name: str | None = Form(default=None),
) -> BOMRead:
    content = file.file.read()
    bom = bom_service.import_new_bom(
        db, actor=actor, content=content, filename=file.filename, name=name
    )
    return BOMRead.model_validate(bom)


@router.post("/import/preview", response_model=BOMImportPreviewRead)
def preview_import_bom(
    db: DatabaseSession,
    _: AdminUser,
    file: UploadFile = File(...),
) -> BOMImportPreviewRead:
    return bom_service.preview_new_bom(db, content=file.file.read(), filename=file.filename)


@router.post("/import/confirm", response_model=BOMRead, status_code=201)
def confirm_import_bom(
    payload: BOMImportConfirm,
    db: DatabaseSession,
    actor: AdminUser,
) -> BOMRead:
    return BOMRead.model_validate(bom_service.confirm_new_bom(db, actor=actor, payload=payload))


@router.get("/{bom_id}", response_model=BOMRead)
def get_bom(
    bom_id: UUID,
    db: DatabaseSession,
    _: CurrentUser,
) -> BOMRead:
    return BOMRead.model_validate(bom_service.get_bom(db, bom_id))


@router.get("/{bom_id}/history", response_model=Page[BOMHistoryEntryRead])
def list_bom_history(
    bom_id: UUID,
    db: DatabaseSession,
    pagination: Pagination,
    _: CurrentUser,
) -> Page[BOMHistoryEntryRead]:
    return bom_service.list_bom_history(
        db,
        bom_id=bom_id,
        page=pagination.page,
        page_size=pagination.page_size,
    )


@router.patch("/{bom_id}", response_model=BOMRead)
def update_bom(
    bom_id: UUID,
    payload: BOMUpdate,
    db: DatabaseSession,
    actor: AdminUser,
) -> BOMRead:
    return BOMRead.model_validate(
        bom_service.update_bom(db, actor=actor, bom_id=bom_id, payload=payload)
    )


@router.delete("/{bom_id}", response_model=MessageResponse)
def delete_bom(
    bom_id: UUID,
    db: DatabaseSession,
    actor: AdminUser,
) -> MessageResponse:
    bom_service.delete_bom(db, actor=actor, bom_id=bom_id)
    return MessageResponse(message="BOM deleted")


@router.post("/{bom_id}/components", response_model=BOMRead, status_code=201)
def add_bom_component(
    bom_id: UUID,
    payload: BOMComponentInput,
    db: DatabaseSession,
    actor: AdminUser,
) -> BOMRead:
    return BOMRead.model_validate(
        bom_service.add_component(db, actor=actor, bom_id=bom_id, payload=payload)
    )


@router.patch("/{bom_id}/components/{component_id}", response_model=BOMRead)
def update_bom_component(
    bom_id: UUID,
    component_id: UUID,
    payload: BOMComponentUpdate,
    db: DatabaseSession,
    actor: AdminUser,
) -> BOMRead:
    return BOMRead.model_validate(
        bom_service.update_component(
            db, actor=actor, bom_id=bom_id, component_id=component_id, payload=payload
        )
    )


@router.delete("/{bom_id}/components/{component_id}", response_model=BOMRead)
def delete_bom_component(
    bom_id: UUID,
    component_id: UUID,
    db: DatabaseSession,
    actor: AdminUser,
) -> BOMRead:
    return BOMRead.model_validate(
        bom_service.delete_component(db, actor=actor, bom_id=bom_id, component_id=component_id)
    )


@router.post("/{bom_id}/import", response_model=BOMRead)
def import_into_bom(
    bom_id: UUID,
    db: DatabaseSession,
    actor: AdminUser,
    file: UploadFile = File(...),
) -> BOMRead:
    content = file.file.read()
    bom = bom_service.import_into_bom(
        db, actor=actor, bom_id=bom_id, content=content, filename=file.filename
    )
    return BOMRead.model_validate(bom)


@router.post("/{bom_id}/import/preview", response_model=BOMImportPreviewRead)
def preview_import_into_bom(
    bom_id: UUID,
    db: DatabaseSession,
    _: AdminUser,
    file: UploadFile = File(...),
) -> BOMImportPreviewRead:
    return bom_service.preview_into_bom(
        db, bom_id=bom_id, content=file.file.read(), filename=file.filename
    )


@router.post("/{bom_id}/import/confirm", response_model=BOMRead)
def confirm_import_into_bom(
    bom_id: UUID,
    payload: BOMImportConfirm,
    db: DatabaseSession,
    actor: AdminUser,
) -> BOMRead:
    return BOMRead.model_validate(
        bom_service.confirm_into_bom(db, actor=actor, bom_id=bom_id, payload=payload)
    )
