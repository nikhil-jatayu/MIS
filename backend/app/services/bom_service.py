from __future__ import annotations

import csv
import hashlib
import io
import re
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any
from uuid import UUID

from openpyxl import load_workbook
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.errors import ConflictError, NotFoundError, UnprocessableError
from app.models.audit import AuditLog
from app.models.bom import BOM, BOMComponent
from app.models.inventory import InventoryItem
from app.models.project import Project
from app.models.user import User
from app.schemas.bom import (
    BOMComponentInput,
    BOMComponentUpdate,
    BOMCreate,
    BOMHistoryChangeRead,
    BOMHistoryEntryRead,
    BOMImportConfirm,
    BOMImportPreviewComponent,
    BOMImportPreviewRead,
    BOMRead,
    BOMUpdate,
)
from app.schemas.common import Page
from app.schemas.user import UserSummary
from app.services import audit_service
from app.services.pagination import build_page, paginate


def bom_load_options() -> tuple:
    return (
        selectinload(BOM.creator),
        selectinload(BOM.components).selectinload(BOMComponent.item),
    )


def bom_query():
    return select(BOM).options(*bom_load_options())


def get_bom(db: Session, bom_id: UUID, *, for_update: bool = False) -> BOM:
    statement = bom_query().where(BOM.id == bom_id).execution_options(populate_existing=True)
    if for_update:
        statement = statement.with_for_update()
    bom = db.scalar(statement)
    if not bom:
        raise NotFoundError("BOM not found")
    return bom


def bom_snapshot(bom: BOM) -> dict[str, Any]:
    return {
        "id": str(bom.id),
        "name": bom.name,
        "description": bom.description,
        "components": [
            {
                "item_id": str(component.item_id),
                "sku": component.item.sku,
                "item_name": component.item.name,
                "quantity_per_unit": component.quantity_per_unit,
            }
            for component in bom.components
        ],
    }


def _ensure_unique_name(db: Session, name: str, *, exclude_id: UUID | None = None) -> None:
    statement = select(BOM.id).where(func.lower(BOM.name) == name.lower())
    if exclude_id:
        statement = statement.where(BOM.id != exclude_id)
    if db.scalar(statement):
        raise ConflictError("A BOM with this name already exists", code="BOM_NAME_EXISTS")


def _validate_component_items(db: Session, inputs: list[BOMComponentInput]) -> dict[UUID, Any]:
    item_ids = [component.item_id for component in inputs]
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


def _build_component(bom_id: UUID, component: BOMComponentInput) -> BOMComponent:
    return BOMComponent(
        bom_id=bom_id,
        item_id=component.item_id,
        quantity_per_unit=component.quantity_per_unit,
    )


def list_boms(
    db: Session,
    *,
    page: int,
    page_size: int,
    q: str | None = None,
    sort: str = "name",
    order: str = "asc",
) -> Page[BOMRead]:
    statement = bom_query()
    if q:
        pattern = f"%{q.strip().lower()}%"
        statement = statement.where(
            func.lower(BOM.name).like(pattern)
            | func.lower(func.coalesce(BOM.description, "")).like(pattern)
        )
    sort_columns = {
        "name": BOM.name,
        "created_at": BOM.created_at,
        "updated_at": BOM.updated_at,
    }
    sort_column = sort_columns.get(sort, BOM.name)
    statement = statement.order_by(sort_column.desc() if order == "desc" else sort_column.asc())
    items, total = paginate(db, statement, page=page, page_size=page_size)
    return build_page([BOMRead.model_validate(bom) for bom in items], total, page, page_size)


def create_bom(db: Session, *, actor: User, payload: BOMCreate) -> BOM:
    _ensure_unique_name(db, payload.name)
    _validate_component_items(db, payload.components)
    bom = BOM(name=payload.name, description=payload.description, created_by=actor.id)
    db.add(bom)
    db.flush()
    for component in payload.components:
        db.add(_build_component(bom.id, component))
    db.flush()
    bom = get_bom(db, bom.id)
    audit_service.record(
        db,
        actor_id=actor.id,
        action="CREATE",
        entity="bom",
        entity_id=bom.id,
        after=bom_snapshot(bom),
    )
    db.commit()
    return get_bom(db, bom.id)


def update_bom(db: Session, *, actor: User, bom_id: UUID, payload: BOMUpdate) -> BOM:
    bom = get_bom(db, bom_id, for_update=True)
    before = bom_snapshot(bom)
    updates = payload.model_dump(exclude_unset=True)
    if "name" in updates and updates["name"] != bom.name:
        _ensure_unique_name(db, updates["name"], exclude_id=bom.id)
        bom.name = updates["name"]
    if "description" in updates:
        bom.description = updates["description"]
    if payload.components is not None:
        _validate_component_items(db, payload.components)
        for component in list(bom.components):
            db.delete(component)
        db.flush()
        for component in payload.components:
            db.add(_build_component(bom.id, component))
    db.flush()
    bom = get_bom(db, bom.id)
    after = bom_snapshot(bom)
    if before != after:
        bom.updated_at = datetime.now(UTC)
        audit_service.record(
            db,
            actor_id=actor.id,
            action="UPDATE",
            entity="bom",
            entity_id=bom.id,
            before=before,
            after=after,
        )
    db.commit()
    return get_bom(db, bom.id)


def add_component(db: Session, *, actor: User, bom_id: UUID, payload: BOMComponentInput) -> BOM:
    bom = get_bom(db, bom_id, for_update=True)
    _validate_component_items(db, [payload])
    if any(component.item_id == payload.item_id for component in bom.components):
        raise ConflictError(
            "This inventory item is already part of the BOM", code="DUPLICATE_BOM_COMPONENT"
        )
    before = bom_snapshot(bom)
    bom.updated_at = datetime.now(UTC)
    db.add(_build_component(bom.id, payload))
    db.flush()
    bom = get_bom(db, bom.id)
    audit_service.record(
        db,
        actor_id=actor.id,
        action="BOM_COMPONENT_ADDED",
        entity="bom",
        entity_id=bom.id,
        before=before,
        after=bom_snapshot(bom),
    )
    db.commit()
    return get_bom(db, bom.id)


def update_component(
    db: Session,
    *,
    actor: User,
    bom_id: UUID,
    component_id: UUID,
    payload: BOMComponentUpdate,
) -> BOM:
    bom = get_bom(db, bom_id, for_update=True)
    component = next((row for row in bom.components if row.id == component_id), None)
    if not component:
        raise NotFoundError("BOM component not found")
    before = bom_snapshot(bom)
    new_item_id = payload.item_id if payload.item_id is not None else component.item_id
    if new_item_id != component.item_id:
        _validate_component_items(db, [BOMComponentInput(item_id=new_item_id, quantity_per_unit=1)])
        if any(row.item_id == new_item_id and row.id != component.id for row in bom.components):
            raise ConflictError(
                "This inventory item is already part of the BOM",
                code="DUPLICATE_BOM_COMPONENT",
            )
        component.item_id = new_item_id
    if payload.quantity_per_unit is not None:
        component.quantity_per_unit = payload.quantity_per_unit
    db.flush()
    bom = get_bom(db, bom.id)
    after = bom_snapshot(bom)
    if before != after:
        bom.updated_at = datetime.now(UTC)
        audit_service.record(
            db,
            actor_id=actor.id,
            action="BOM_COMPONENT_UPDATED",
            entity="bom",
            entity_id=bom.id,
            before=before,
            after=after,
        )
    db.commit()
    return get_bom(db, bom.id)


def delete_component(db: Session, *, actor: User, bom_id: UUID, component_id: UUID) -> BOM:
    bom = get_bom(db, bom_id, for_update=True)
    component = next((row for row in bom.components if row.id == component_id), None)
    if not component:
        raise NotFoundError("BOM component not found")
    before = bom_snapshot(bom)
    bom.updated_at = datetime.now(UTC)
    db.delete(component)
    db.flush()
    bom = get_bom(db, bom.id)
    audit_service.record(
        db,
        actor_id=actor.id,
        action="BOM_COMPONENT_REMOVED",
        entity="bom",
        entity_id=bom.id,
        before=before,
        after=bom_snapshot(bom),
    )
    db.commit()
    return get_bom(db, bom.id)


def delete_bom(db: Session, *, actor: User, bom_id: UUID) -> None:
    bom = get_bom(db, bom_id)
    references = int(
        db.scalar(select(func.count()).select_from(Project).where(Project.bom_id == bom.id)) or 0
    )
    if references:
        raise ConflictError(
            "This BOM is used by one or more projects and cannot be deleted",
            code="BOM_IN_USE",
        )
    before = bom_snapshot(bom)
    db.delete(bom)
    audit_service.record(
        db,
        actor_id=actor.id,
        action="DELETE",
        entity="bom",
        entity_id=bom.id,
        before=before,
    )
    db.commit()


SKU_HEADER_ALIASES = (
    "sku",
    "item_sku",
    "component_sku",
    "component",
    "part_number",
    "component_code",
)
QUANTITY_HEADER_ALIASES = (
    "quantity",
    "quantity_per_unit",
    "qty",
    "qty_per_unit",
    "required_quantity",
    "units",
)
NAME_HEADER_ALIASES = ("name", "item_name", "component_name", "description")

EXCEL_SKU_HEADER_ALIASES = (
    "jes_part_no",
    "jes_part_number",
    "sku",
    "item_sku",
    "component_sku",
)
EXCEL_QTY_HEADER_ALIASES = (
    "qty_pcb",
    "qty_per_pcb",
    "quantity_per_unit",
    "qty",
    "quantity",
)
EXCEL_DESCRIPTION_HEADER_ALIASES = (
    "part_description",
    "description",
    "item_name",
    "component_name",
    "part_name",
    "name",
)
EXCEL_MPN_HEADER_ALIASES = (
    "manufacturer_part_number",
    "manufacturer_part_no",
    "manufacturer_partnumber",
    "part_number",
    "mpn",
)
EXCEL_FOOTER_MARKERS = ("prepared by", "verified by", "revision no")


def _normalise_header(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", value.strip().lower()).strip("_")


def _cell_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def _excel_sku(description: str, mpn: str) -> str:
    raw = " ".join(part for part in (description, mpn) if part).upper()
    slug = re.sub(r"[^A-Z0-9]+", "-", raw).strip("-")
    if not slug:
        slug = "BOM-" + hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12].upper()
    if len(slug) > 90:
        digest = hashlib.sha1(raw.encode("utf-8")).hexdigest()[:10].upper()
        slug = f"{slug[:78].rstrip('-')}-{digest}"
    return slug


def _excel_item_name(description: str, mpn: str, sku: str) -> str:
    parts = [part for part in (description, mpn) if part]
    if parts:
        return " - ".join(parts)[:200]
    return f"Item {sku}"[:200]


def _parse_excel_sheet(worksheet: Any) -> list[dict[str, str]]:
    rows_iter = worksheet.iter_rows(values_only=True)
    mapping: dict[str, int] = {}
    header_line = 0
    for row_number, values in enumerate(rows_iter, start=1):
        if row_number > 60:
            break
        normalised = [_normalise_header(_cell_text(value)) for value in values]
        candidate = {name: index for index, name in enumerate(normalised) if name}
        if not candidate:
            continue
        has_qty = any(alias in candidate for alias in EXCEL_QTY_HEADER_ALIASES)
        has_identity = any(
            alias in candidate
            for alias in (
                *EXCEL_SKU_HEADER_ALIASES,
                *EXCEL_DESCRIPTION_HEADER_ALIASES,
                *EXCEL_MPN_HEADER_ALIASES,
            )
        )
        if has_qty and has_identity:
            mapping = candidate
            header_line = row_number
            break
    if header_line == 0:
        raise UnprocessableError(
            "The BOM Excel sheet does not contain a header row with a QTY/PCB column",
            code="INVALID_BOM_EXCEL",
        )

    def column_index(aliases: tuple[str, ...]) -> int | None:
        return next((mapping[alias] for alias in aliases if alias in mapping), None)

    sku_index = column_index(EXCEL_SKU_HEADER_ALIASES)
    qty_index = column_index(EXCEL_QTY_HEADER_ALIASES)
    description_index = column_index(EXCEL_DESCRIPTION_HEADER_ALIASES)
    mpn_index = column_index(EXCEL_MPN_HEADER_ALIASES)
    serial_index = mapping.get("sr_no")
    assert qty_index is not None

    components: dict[str, dict[str, Any]] = {}

    def value_at(values: tuple[Any, ...], index: int | None) -> str:
        if index is None or index >= len(values):
            return ""
        return _cell_text(values[index])

    for line_number, values in enumerate(rows_iter, start=header_line + 1):
        texts = [_cell_text(value) for value in values]
        if not any(texts):
            continue
        lowered = [text.lower() for text in texts[:3] if text]
        if any(marker in text for text in lowered for marker in EXCEL_FOOTER_MARKERS):
            break
        serial = value_at(values, serial_index)
        if serial_index is not None and serial:
            if not re.fullmatch(r"\d+", serial.rstrip(". ")):
                break
        raw_qty = value_at(values, qty_index)
        description = value_at(values, description_index)
        mpn = value_at(values, mpn_index)
        jes_part = value_at(values, sku_index).upper()
        if not raw_qty and not (jes_part or description or mpn):
            continue
        try:
            parsed = Decimal(raw_qty)
        except InvalidOperation as exc:
            raise UnprocessableError(
                f"Row {line_number} has an invalid QTY/PCB value: {raw_qty!r}",
                code="INVALID_BOM_EXCEL",
            ) from exc
        if parsed <= 0 or parsed != parsed.to_integral_value():
            raise UnprocessableError(
                f"Row {line_number} QTY/PCB must be a positive whole number",
                code="INVALID_BOM_EXCEL",
            )
        sku = jes_part or _excel_sku(description, mpn)
        if not sku:
            raise UnprocessableError(
                f"Row {line_number} does not identify a component",
                code="INVALID_BOM_EXCEL",
            )
        existing_row = components.get(sku)
        if existing_row:
            existing_row["quantity"] = str(int(existing_row["quantity"]) + int(parsed))
            continue
        components[sku] = {
            "sku": sku,
            "name": _excel_item_name(description, mpn, sku),
            "quantity": str(int(parsed)),
        }

    if not components:
        raise UnprocessableError(
            "The BOM Excel sheet has no component rows", code="INVALID_BOM_EXCEL"
        )
    return list(components.values())


def _parse_excel(content: bytes) -> list[dict[str, str]]:
    if not content:
        raise UnprocessableError("The BOM Excel file is empty", code="INVALID_BOM_EXCEL")
    try:
        workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    except Exception as exc:
        raise UnprocessableError(
            "The BOM file must be a valid .xlsx Excel workbook", code="INVALID_BOM_EXCEL"
        ) from exc
    try:
        worksheet = workbook.worksheets[0] if workbook.worksheets else None
        if worksheet is None:
            raise UnprocessableError(
                "The BOM Excel workbook has no worksheets", code="INVALID_BOM_EXCEL"
            )
        return _parse_excel_sheet(worksheet)
    finally:
        workbook.close()


def _is_excel_upload(content: bytes, filename: str | None) -> bool:
    if content[:2] == b"PK":
        return True
    return bool(filename and filename.lower().endswith((".xlsx", ".xlsm")))


def _parse_import_file(content: bytes, filename: str | None) -> list[dict[str, str]]:
    if _is_excel_upload(content, filename):
        return _parse_excel(content)
    return _parse_csv(content)


def _parse_csv(content: bytes) -> list[dict[str, str]]:
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise UnprocessableError(
            "The BOM file must be UTF-8 encoded CSV", code="INVALID_BOM_CSV"
        ) from exc
    if not text.strip():
        raise UnprocessableError("The BOM CSV file is empty", code="INVALID_BOM_CSV")
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise UnprocessableError("The BOM CSV file has no header row", code="INVALID_BOM_CSV")
    header_map = {_normalise_header(name): name for name in reader.fieldnames if name}
    sku_header = next(
        (header_map[alias] for alias in SKU_HEADER_ALIASES if alias in header_map), None
    )
    qty_header = next(
        (header_map[alias] for alias in QUANTITY_HEADER_ALIASES if alias in header_map), None
    )
    name_header = next(
        (header_map[alias] for alias in NAME_HEADER_ALIASES if alias in header_map), None
    )
    if not sku_header or not qty_header:
        raise UnprocessableError(
            "BOM CSV requires a SKU column (sku/item_sku/component_sku) and a quantity column "
            "(quantity/quantity_per_unit/qty)",
            code="INVALID_BOM_CSV",
        )

    rows: list[dict[str, str]] = []
    seen: set[str] = set()
    for line_number, row in enumerate(reader, start=2):
        raw_sku = (row.get(sku_header) or "").strip()
        raw_qty = (row.get(qty_header) or "").strip()
        if not raw_sku and not raw_qty:
            continue
        sku = raw_sku.upper()
        if not sku:
            raise UnprocessableError(f"Row {line_number} is missing a SKU", code="INVALID_BOM_CSV")
        try:
            parsed = Decimal(raw_qty)
        except InvalidOperation as exc:
            raise UnprocessableError(
                f"Row {line_number} has an invalid quantity: {raw_qty!r}",
                code="INVALID_BOM_CSV",
            ) from exc
        if parsed <= 0 or parsed != parsed.to_integral_value():
            raise UnprocessableError(
                f"Row {line_number} quantity must be a positive whole number",
                code="INVALID_BOM_CSV",
            )
        if sku in seen:
            raise UnprocessableError(
                f"SKU {sku} appears more than once in the CSV file", code="INVALID_BOM_CSV"
            )
        seen.add(sku)
        name = (row.get(name_header) or "").strip() if name_header else ""
        rows.append({"sku": sku, "name": name, "quantity": str(int(parsed))})
    if not rows:
        raise UnprocessableError("The BOM CSV file has no component rows", code="INVALID_BOM_CSV")
    return rows


def _resolve_import_items(
    db: Session, actor: User, rows: list[dict[str, str]]
) -> dict[str, InventoryItem]:
    skus = [row["sku"] for row in rows]
    items = list(
        db.scalars(select(InventoryItem).where(func.upper(InventoryItem.sku).in_(skus))).all()
    )
    by_sku = {item.sku.upper(): item for item in items}
    for row in rows:
        if row["sku"] in by_sku:
            continue
        item_name = (row["name"] or f"Item {row['sku']}")[:200]
        item = InventoryItem(
            name=item_name,
            sku=row["sku"],
            quantity_available=0,
        )
        db.add(item)
        db.flush()
        audit_service.record(
            db,
            actor_id=actor.id,
            action="CREATE",
            entity="inventory_item",
            entity_id=item.id,
            after={
                "id": str(item.id),
                "name": item.name,
                "sku": item.sku,
                "quantity_available": item.quantity_available,
                "source": "bom_file_import",
            },
        )
        by_sku[row["sku"]] = item
    return by_sku


def _default_import_name(filename: str | None) -> str:
    fallback_name = Path(filename or "Imported BOM.xlsx").stem.replace("_", " ").strip()
    bom_name = (fallback_name or "Imported BOM").strip()
    if len(bom_name) < 2:
        bom_name = f"BOM {bom_name}".strip()
    return bom_name[:200]


def _create_bom_with_rows(
    db: Session,
    *,
    actor: User,
    name: str,
    description: str | None,
    rows: list[dict[str, str]],
) -> BOM:
    _ensure_unique_name(db, name)
    item_map = _resolve_import_items(db, actor, rows)
    bom = BOM(name=name, description=description, created_by=actor.id)
    db.add(bom)
    db.flush()
    for row in rows:
        db.add(
            BOMComponent(
                bom_id=bom.id,
                item_id=item_map[row["sku"]].id,
                quantity_per_unit=int(row["quantity"]),
            )
        )
    db.flush()
    bom = get_bom(db, bom.id)
    audit_service.record(
        db,
        actor_id=actor.id,
        action="IMPORT",
        entity="bom",
        entity_id=bom.id,
        after=bom_snapshot(bom),
    )
    db.commit()
    return get_bom(db, bom.id)


def import_new_bom(
    db: Session,
    *,
    actor: User,
    content: bytes,
    filename: str | None = None,
    name: str | None = None,
) -> BOM:
    rows = _parse_import_file(content, filename)
    bom_name = (name or _default_import_name(filename)).strip()[:200]
    return _create_bom_with_rows(db, actor=actor, name=bom_name, description=None, rows=rows)


def import_into_bom(
    db: Session,
    *,
    actor: User,
    bom_id: UUID,
    content: bytes,
    filename: str | None = None,
) -> BOM:
    bom = get_bom(db, bom_id, for_update=True)
    rows = _parse_import_file(content, filename)
    item_map = _resolve_import_items(db, actor, rows)
    before = bom_snapshot(bom)
    existing = {component.item_id: component for component in bom.components}
    for row in rows:
        item = item_map[row["sku"]]
        quantity = int(row["quantity"])
        component = existing.get(item.id)
        if component:
            component.quantity_per_unit = quantity
        else:
            db.add(
                BOMComponent(
                    bom_id=bom.id,
                    item_id=item.id,
                    quantity_per_unit=quantity,
                )
            )
    db.flush()
    bom = get_bom(db, bom.id)
    after = bom_snapshot(bom)
    if before != after:
        bom.updated_at = datetime.now(UTC)
        audit_service.record(
            db,
            actor_id=actor.id,
            action="IMPORT",
            entity="bom",
            entity_id=bom.id,
            before=before,
            after=after,
        )
    db.commit()
    return get_bom(db, bom.id)


def _preview_from_rows(
    db: Session,
    rows: list[dict[str, str]],
    *,
    filename: str | None,
    bom: BOM | None = None,
) -> BOMImportPreviewRead:
    skus = [row["sku"] for row in rows]
    items = list(
        db.scalars(select(InventoryItem).where(func.upper(InventoryItem.sku).in_(skus))).all()
    )
    by_sku = {item.sku.upper(): item for item in items}
    components: list[BOMImportPreviewComponent] = []
    for row in rows:
        item = by_sku.get(row["sku"])
        components.append(
            BOMImportPreviewComponent(
                sku=row["sku"],
                name=item.name if item else (row["name"] or f"Item {row['sku']}")[:200],
                quantity_per_unit=int(row["quantity"]),
                item_id=item.id if item else None,
                quantity_available=item.quantity_available if item else None,
                creates_inventory_item=item is None,
            )
        )
    return BOMImportPreviewRead(
        bom_id=bom.id if bom else None,
        name=bom.name if bom else _default_import_name(filename),
        description=bom.description if bom else None,
        components=components,
    )


def preview_new_bom(
    db: Session,
    *,
    content: bytes,
    filename: str | None = None,
) -> BOMImportPreviewRead:
    rows = _parse_import_file(content, filename)
    return _preview_from_rows(db, rows, filename=filename)


def preview_into_bom(
    db: Session,
    *,
    bom_id: UUID,
    content: bytes,
    filename: str | None = None,
) -> BOMImportPreviewRead:
    bom = get_bom(db, bom_id)
    rows = _parse_import_file(content, filename)
    return _preview_from_rows(db, rows, filename=filename, bom=bom)


def _rows_from_payload(payload: BOMImportConfirm) -> list[dict[str, str]]:
    return [
        {
            "sku": component.sku,
            "name": component.name or "",
            "quantity": str(component.quantity_per_unit),
        }
        for component in payload.components
    ]


def confirm_new_bom(db: Session, *, actor: User, payload: BOMImportConfirm) -> BOM:
    return _create_bom_with_rows(
        db,
        actor=actor,
        name=payload.name,
        description=payload.description,
        rows=_rows_from_payload(payload),
    )


def confirm_into_bom(
    db: Session,
    *,
    actor: User,
    bom_id: UUID,
    payload: BOMImportConfirm,
) -> BOM:
    bom = get_bom(db, bom_id, for_update=True)
    before = bom_snapshot(bom)
    if payload.name != bom.name:
        _ensure_unique_name(db, payload.name, exclude_id=bom.id)
        bom.name = payload.name
    bom.description = payload.description
    rows = _rows_from_payload(payload)
    item_map = _resolve_import_items(db, actor, rows)
    desired = {item_map[row["sku"]].id: int(row["quantity"]) for row in rows}
    existing = {component.item_id: component for component in bom.components}
    for item_id, quantity in desired.items():
        component = existing.get(item_id)
        if component:
            component.quantity_per_unit = quantity
        else:
            db.add(
                BOMComponent(
                    bom_id=bom.id,
                    item_id=item_id,
                    quantity_per_unit=quantity,
                )
            )
    for item_id, component in existing.items():
        if item_id not in desired:
            db.delete(component)
    db.flush()
    bom = get_bom(db, bom.id)
    after = bom_snapshot(bom)
    if before != after:
        bom.updated_at = datetime.now(UTC)
        audit_service.record(
            db,
            actor_id=actor.id,
            action="IMPORT",
            entity="bom",
            entity_id=bom.id,
            before=before,
            after=after,
        )
    db.commit()
    return get_bom(db, bom.id)


def _component_map(snapshot: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    if not snapshot:
        return {}
    mapped: dict[str, dict[str, Any]] = {}
    for component in snapshot.get("components") or []:
        key = component.get("item_id") or component.get("sku")
        if key:
            mapped[str(key)] = component
    return mapped


def _component_changes(
    before: dict[str, Any] | None, after: dict[str, Any] | None
) -> list[BOMHistoryChangeRead]:
    before_map = _component_map(before)
    after_map = _component_map(after)
    keys = sorted(
        before_map.keys() | after_map.keys(),
        key=lambda key: str((after_map.get(key) or before_map.get(key) or {}).get("sku") or key),
    )
    changes: list[BOMHistoryChangeRead] = []
    for key in keys:
        previous = before_map.get(key)
        current = after_map.get(key)
        if previous is None and current is not None:
            changes.append(
                BOMHistoryChangeRead(
                    change_type="ADDED",
                    sku=str(current.get("sku") or key),
                    item_name=current.get("item_name"),
                    quantity_per_unit=current.get("quantity_per_unit"),
                )
            )
        elif previous is not None and current is None:
            changes.append(
                BOMHistoryChangeRead(
                    change_type="REMOVED",
                    sku=str(previous.get("sku") or key),
                    item_name=previous.get("item_name"),
                    previous_quantity=previous.get("quantity_per_unit"),
                )
            )
        elif previous is not None and current is not None:
            if previous.get("quantity_per_unit") != current.get("quantity_per_unit"):
                changes.append(
                    BOMHistoryChangeRead(
                        change_type="QUANTITY_CHANGED",
                        sku=str(current.get("sku") or key),
                        item_name=current.get("item_name"),
                        previous_quantity=previous.get("quantity_per_unit"),
                        quantity_per_unit=current.get("quantity_per_unit"),
                    )
                )
    return changes


def _history_entry(log: AuditLog) -> BOMHistoryEntryRead:
    before = log.before
    after = log.after
    if before is None:
        count = len((after or {}).get("components") or [])
        summary = (
            f"Imported {count} component{'' if count == 1 else 's'}"
            if log.action == "IMPORT"
            else f"Created BOM with {count} component{'' if count == 1 else 's'}"
        )
        changes: list[BOMHistoryChangeRead] = []
    else:
        changes = _component_changes(before, after)
        if changes:
            summary = {
                "IMPORT": "Re-imported components from Excel",
                "UPDATE": "BOM components updated",
                "BOM_COMPONENT_ADDED": "Component added",
                "BOM_COMPONENT_UPDATED": "Component updated",
                "BOM_COMPONENT_REMOVED": "Component removed",
            }.get(log.action, "BOM components updated")
        else:
            previous_name = before.get("name")
            current_name = (after or {}).get("name")
            if previous_name != current_name:
                summary = f"Renamed BOM from “{previous_name}” to “{current_name}”"
            elif before.get("description") != (after or {}).get("description"):
                summary = "BOM description updated"
            else:
                summary = "BOM updated"
    return BOMHistoryEntryRead(
        id=log.id,
        action=log.action,
        summary=summary,
        changes=changes,
        actor=UserSummary.model_validate(log.actor) if log.actor else None,
        created_at=log.created_at,
    )


def list_bom_history(
    db: Session,
    *,
    bom_id: UUID,
    page: int,
    page_size: int,
) -> Page[BOMHistoryEntryRead]:
    exists = db.scalar(select(BOM.id).where(BOM.id == bom_id))
    if not exists:
        raise NotFoundError("BOM not found")
    statement = (
        select(AuditLog)
        .options(selectinload(AuditLog.actor))
        .where(AuditLog.entity == "bom", AuditLog.entity_id == str(bom_id))
        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
    )
    items, total = paginate(db, statement, page=page, page_size=page_size)
    return build_page([_history_entry(item) for item in items], total, page, page_size)
