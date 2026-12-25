from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, ForeignKey, Integer, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.inventory import InventoryItem
    from app.models.user import User


class BOM(TimestampMixin, Base):
    """Reusable bill-of-materials template used by Production and R&D projects."""

    __tablename__ = "boms"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(200), nullable=False, unique=True, index=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )

    creator: Mapped["User"] = relationship(foreign_keys=[created_by], lazy="raise")
    components: Mapped[list["BOMComponent"]] = relationship(
        back_populates="bom",
        cascade="all, delete-orphan",
        lazy="raise",
        order_by="BOMComponent.created_at",
    )

    def __repr__(self) -> str:  # pragma: no cover
        return f"<BOM {self.name}>"


class BOMComponent(TimestampMixin, Base):
    __tablename__ = "bom_components"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    bom_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("boms.id", ondelete="CASCADE"), nullable=False, index=True
    )
    item_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("inventory_items.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    quantity_per_unit: Mapped[int] = mapped_column(Integer, nullable=False)

    bom: Mapped["BOM"] = relationship(back_populates="components", lazy="raise")
    item: Mapped["InventoryItem"] = relationship(lazy="raise")

    __table_args__ = (
        UniqueConstraint("bom_id", "item_id", name="uq_bom_component_item"),
        CheckConstraint("quantity_per_unit > 0", name="quantity_per_unit_positive"),
    )
