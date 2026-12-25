from __future__ import annotations

from datetime import date, datetime
from enum import StrEnum
from typing import Any
from uuid import UUID


class UserRole(StrEnum):
    SUPER_ADMIN = "SUPER_ADMIN"
    ADMIN = "ADMIN"
    USER = "USER"


class ProjectType(StrEnum):
    RND = "RND"
    PRODUCTION = "PRODUCTION"


class ProjectStatus(StrEnum):
    BOM_VERIFICATION = "BOM_VERIFICATION"
    BOM_PREPARATION = "BOM_PREPARATION"
    PENDING_INVENTORY = "PENDING_INVENTORY"
    READY_FOR_PRODUCTION = "READY_FOR_PRODUCTION"
    AWAITING_DELIVERY = "AWAITING_DELIVERY"
    IN_PRODUCTION = "IN_PRODUCTION"
    TESTING = "TESTING"
    QUALITY = "QUALITY"
    DISPATCH = "DISPATCH"
    COMPLETED = "COMPLETED"
    # R&D projects use a simplified, manually-logged workflow.
    IN_PROGRESS = "IN_PROGRESS"
    # Kept for existing records only.
    IN_TESTING = "IN_TESTING"
    ASSEMBLY = "ASSEMBLY"
    FINAL_TESTING = "FINAL_TESTING"
    PACKAGING = "PACKAGING"


class ProductionStage(StrEnum):
    """Quantity-tracked production stages, in workflow order."""

    STORE = "STORE"
    PRODUCTION = "PRODUCTION"
    TESTING = "TESTING"
    QUALITY = "QUALITY"
    DISPATCH = "DISPATCH"


PRODUCTION_STAGE_ORDER: tuple[ProductionStage, ...] = (
    ProductionStage.STORE,
    ProductionStage.PRODUCTION,
    ProductionStage.TESTING,
    ProductionStage.QUALITY,
    ProductionStage.DISPATCH,
)


class Priority(StrEnum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class Department(StrEnum):
    MANAGEMENT = "management"
    R_D = "R_D"
    PRODUCTION = "production"
    TESTING = "testing"
    QUALITY = "quality"
    DISPATCH = "dispatch"
    STORE = "store"
    OTHER = "other"


STAGE_DEPARTMENT = {
    ProductionStage.STORE: Department.STORE,
    ProductionStage.PRODUCTION: Department.PRODUCTION,
    ProductionStage.TESTING: Department.TESTING,
    ProductionStage.QUALITY: Department.QUALITY,
    ProductionStage.DISPATCH: Department.DISPATCH,
}

STAGE_STATUS = {
    ProductionStage.STORE: ProjectStatus.IN_PRODUCTION,
    ProductionStage.PRODUCTION: ProjectStatus.IN_PRODUCTION,
    ProductionStage.TESTING: ProjectStatus.TESTING,
    ProductionStage.QUALITY: ProjectStatus.QUALITY,
    ProductionStage.DISPATCH: ProjectStatus.DISPATCH,
}


class PurchaseRequestStatus(StrEnum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    ORDERED = "ORDERED"
    DELIVERED = "DELIVERED"


class AlertType(StrEnum):
    STANDARD = "STANDARD"
    ESCALATED = "ESCALATED"


class TestResult(StrEnum):
    PASS = "PASS"
    FAIL = "FAIL"


ACTIVE_PROJECT_STATUSES = {
    ProjectStatus.BOM_VERIFICATION,
    ProjectStatus.BOM_PREPARATION,
    ProjectStatus.PENDING_INVENTORY,
    ProjectStatus.READY_FOR_PRODUCTION,
    ProjectStatus.AWAITING_DELIVERY,
    ProjectStatus.IN_PRODUCTION,
    ProjectStatus.TESTING,
    ProjectStatus.QUALITY,
    ProjectStatus.DISPATCH,
    ProjectStatus.IN_PROGRESS,
    ProjectStatus.IN_TESTING,
    ProjectStatus.ASSEMBLY,
    ProjectStatus.FINAL_TESTING,
    ProjectStatus.PACKAGING,
}

PRODUCTION_PROJECT_STATUSES = {
    ProjectStatus.BOM_VERIFICATION,
    ProjectStatus.BOM_PREPARATION,
    ProjectStatus.PENDING_INVENTORY,
    ProjectStatus.READY_FOR_PRODUCTION,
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

OPEN_PURCHASE_STATUSES = {
    PurchaseRequestStatus.PENDING,
    PurchaseRequestStatus.APPROVED,
    PurchaseRequestStatus.ORDERED,
}


def json_safe(value: Any) -> Any:
    """Convert ORM-friendly Python values into JSON-serialisable values."""
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, StrEnum):
        return value.value
    if isinstance(value, dict):
        return {str(key): json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [json_safe(item) for item in value]
    return str(value)
