"""Input and output contracts for administrator inventory operations."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator


StockStatus = Literal["in_stock", "low_stock", "out_of_stock"]
MovementAction = Literal["increase", "decrease", "set"]
Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Notes = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]


class InventoryQuery(BaseModel):
    search: Annotated[str | None, Field(max_length=255)] = None
    status: StockStatus | None = None


class MovementQuery(BaseModel):
    book_id: Annotated[int | None, Field(gt=0)] = None
    limit: Annotated[int, Field(ge=1, le=100)] = 25
    offset: Annotated[int, Field(ge=0)] = 0


class StockAdjustment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: MovementAction
    quantity: Annotated[int, Field(ge=0, le=2147483647)]
    reason: Reason
    notes: Notes | None = None

    @model_validator(mode="after")
    def positive_change(self):
        if self.action != "set" and self.quantity == 0:
            raise ValueError("Increase and decrease quantities must be greater than zero.")
        return self


class ThresholdUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    low_stock_threshold: Annotated[int, Field(ge=0, le=2147483647)]


class InventoryRow(BaseModel):
    book_id: int
    slug: str
    title_en: str
    title_ti: str
    author_en: str
    author_ti: str
    cover_image_url: str | None
    stock_quantity: int
    low_stock_threshold: int
    status: StockStatus
    last_updated: datetime


class MovementRead(BaseModel):
    id: int
    book_id: int
    book_title_en: str
    book_title_ti: str
    previous_quantity: int
    change_quantity: int
    new_quantity: int
    movement_type: Literal["initial", "increase", "decrease", "set"]
    reason: str
    notes: str | None
    administrator: str | None
    created_at: datetime


class MovementPage(BaseModel):
    items: list[MovementRead]
    total: int
