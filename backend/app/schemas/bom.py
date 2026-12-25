from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import Field, field_validator, model_validator

from app.schemas.common import ORMModel
from app.schemas.inventory import InventoryItemRead
from app.schemas.user import UserSummary


class BOMComponentInput(ORMModel):
    item_id: UUID
    quantity_per_unit: int = Field(gt=0, le=1_000_000)


class BOMComponentUpdate(ORMModel):
    item_id: UUID | None = None
    quantity_per_unit: int | None = Field(default=None, gt=0, le=1_000_000)

    @model_validator(mode="after")
    def require_change(self) -> "BOMComponentUpdate":
        if self.item_id is None and self.quantity_per_unit is None:
            raise ValueError("Provide an item or quantity to update")
        return self


class BOMCreate(ORMModel):
    name: str = Field(min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=5000)
    components: list[BOMComponentInput] = Field(default_factory=list)

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        return value.strip()

    @field_validator("description")
    @classmethod
    def strip_description(cls, value: str | None) -> str | None:
        return value.strip() if value else None

    @model_validator(mode="after")
    def unique_components(self) -> "BOMCreate":
        item_ids = [component.item_id for component in self.components]
        if len(item_ids) != len(set(item_ids)):
            raise ValueError("Each inventory item may only appear once in a BOM")
        return self


class BOMUpdate(ORMModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=5000)
    components: list[BOMComponentInput] | None = None

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else value

    @field_validator("description")
    @classmethod
    def strip_description(cls, value: str | None) -> str | None:
        return value.strip() if value else None

    @model_validator(mode="after")
    def validate_update(self) -> "BOMUpdate":
        if self.components is not None:
            item_ids = [component.item_id for component in self.components]
            if len(item_ids) != len(set(item_ids)):
                raise ValueError("Each inventory item may only appear once in a BOM")
        return self


class BOMComponentRead(ORMModel):
    id: UUID
    bom_id: UUID
    item: InventoryItemRead
    quantity_per_unit: int
    created_at: datetime
    updated_at: datetime


class BOMSummary(ORMModel):
    id: UUID
    name: str
    description: str | None = None


class BOMRead(ORMModel):
    id: UUID
    name: str
    description: str | None
    created_by: UUID
    created_at: datetime
    updated_at: datetime
    creator: UserSummary
    components: list[BOMComponentRead]

    @property
    def component_count(self) -> int:
        return len(self.components)


class BOMImportComponentInput(ORMModel):
    sku: str = Field(min_length=1, max_length=100)
    name: str | None = Field(default=None, max_length=200)
    quantity_per_unit: int = Field(gt=0, le=1_000_000)

    @field_validator("sku")
    @classmethod
    def normalise_sku(cls, value: str) -> str:
        return value.strip().upper()

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str | None) -> str | None:
        return value.strip() if value else None


class BOMImportConfirm(ORMModel):
    name: str = Field(min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=5000)
    components: list[BOMImportComponentInput] = Field(min_length=1)

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        return value.strip()

    @field_validator("description")
    @classmethod
    def strip_description(cls, value: str | None) -> str | None:
        return value.strip() if value else None

    @model_validator(mode="after")
    def unique_components(self) -> "BOMImportConfirm":
        skus = [component.sku for component in self.components]
        if len(skus) != len(set(skus)):
            raise ValueError("Each component SKU may only appear once in a BOM")
        return self


class BOMImportPreviewComponent(ORMModel):
    sku: str
    name: str
    quantity_per_unit: int
    item_id: UUID | None = None
    quantity_available: int | None = None
    creates_inventory_item: bool


class BOMImportPreviewRead(ORMModel):
    bom_id: UUID | None = None
    name: str
    description: str | None = None
    components: list[BOMImportPreviewComponent]


class BOMHistoryChangeRead(ORMModel):
    change_type: Literal["ADDED", "REMOVED", "QUANTITY_CHANGED"]
    sku: str
    item_name: str | None = None
    previous_quantity: int | None = None
    quantity_per_unit: int | None = None


class BOMHistoryEntryRead(ORMModel):
    id: UUID
    action: str
    summary: str
    changes: list[BOMHistoryChangeRead]
    actor: UserSummary | None
    created_at: datetime
