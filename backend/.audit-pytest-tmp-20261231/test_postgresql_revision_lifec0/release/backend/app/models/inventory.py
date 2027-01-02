"""Permanent ledger of book stock changes."""

from datetime import UTC, datetime
from typing import Literal

from sqlalchemy import CheckConstraint, DateTime, String, Text
from sqlmodel import Field, SQLModel


class StockMovement(SQLModel, table=True):
    __tablename__ = "stock_movement"
    __table_args__ = (
        CheckConstraint("previous_quantity >= 0", name="ck_stock_movement_previous_nonnegative"),
        CheckConstraint("new_quantity >= 0", name="ck_stock_movement_new_nonnegative"),
        CheckConstraint(
            "new_quantity = previous_quantity + change_quantity",
            name="ck_stock_movement_quantity_balance",
        ),
        CheckConstraint(
            "movement_type IN ('initial', 'increase', 'decrease', 'set')",
            name="ck_stock_movement_type",
        ),
    )

    id: int | None = Field(default=None, primary_key=True)
    book_id: int = Field(foreign_key="book.id", ondelete="RESTRICT", index=True)
    # Legacy books predate administrator attribution and receive a baseline row.
    admin_id: int | None = Field(default=None, foreign_key="meadi_account.id", ondelete="RESTRICT", index=True)
    previous_quantity: int
    change_quantity: int
    new_quantity: int
    movement_type: Literal["initial", "increase", "decrease", "set"] = Field(sa_type=String(8))
    reason: str = Field(max_length=100)
    notes: str | None = Field(default=None, sa_type=Text)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC), sa_type=DateTime(timezone=True))
