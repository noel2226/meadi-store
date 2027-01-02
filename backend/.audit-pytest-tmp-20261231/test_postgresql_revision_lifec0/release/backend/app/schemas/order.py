"""Administrator order API contracts. Monetary values are calculated server-side."""

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, MISSING, StringConstraints, model_validator

OrderStatus = Literal["pending", "confirmed", "processing", "ready_for_shipment", "shipped", "delivered", "cancelled"]
PaymentStatus = Literal["unpaid", "pending", "paid", "failed", "refunded", "partially_refunded"]
Currency = Literal["UGX", "USD"]
Money = Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=2)]
Notes = Annotated[str, StringConstraints(strip_whitespace=True, max_length=5000)]
PositiveId = Annotated[int, Field(gt=0)]


class OrderQuery(BaseModel):
    search: Annotated[str | None, Field(max_length=254)] = None
    status: OrderStatus | None = None
    payment_status: PaymentStatus | None = None
    date_from: date | None = None
    date_to: date | None = None
    customer_id: PositiveId | None = None
    page: Annotated[int, Field(ge=1)] = 1
    per_page: Annotated[int, Field(ge=1, le=100)] = 20

    @model_validator(mode="after")
    def dates_in_order(self):
        if self.date_from and self.date_to and self.date_from > self.date_to:
            raise ValueError("date_from must not be later than date_to")
        return self


class OrderItemInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    book_id: PositiveId
    quantity: Annotated[int, Field(ge=1, le=2147483647)]


class OrderCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    customer_id: PositiveId
    shipping_address_id: PositiveId
    billing_address_id: PositiveId
    currency: Currency
    items: Annotated[list[OrderItemInput], Field(min_length=1, max_length=100)]
    shipping_fee: Money = Decimal("0.00")
    discount_amount: Money = Decimal("0.00")
    customer_notes: Notes | None = None
    administrator_notes: Notes | None = None

    @model_validator(mode="after")
    def unique_books(self):
        if len({item.book_id for item in self.items}) != len(self.items):
            raise ValueError("Each book may appear only once in an order")
        return self


class OrderUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    shipping_address_id: PositiveId | MISSING = MISSING
    billing_address_id: PositiveId | MISSING = MISSING
    shipping_fee: Money | MISSING = MISSING
    discount_amount: Money | MISSING = MISSING
    customer_notes: Notes | None | MISSING = MISSING
    administrator_notes: Notes | None | MISSING = MISSING


class OrderStatusUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: OrderStatus


class OrderItemRead(BaseModel):
    id: int
    book_id: int | None
    book_title: str
    book_title_ti: str
    author: str
    author_ti: str
    book_cover_image_url: str | None
    book_format: str
    quantity: int
    unit_price: Decimal
    currency: Currency
    line_subtotal: Decimal


class OrderSummary(BaseModel):
    id: int
    order_number: str
    customer_id: int
    customer_name: str
    status: OrderStatus
    payment_status: PaymentStatus
    total_amount: Decimal
    currency: Currency
    created_at: datetime
    item_count: int


class OrderRead(OrderSummary):
    customer_email: str
    customer_phone: str | None
    fulfillment_status: str
    inventory_deducted: bool
    subtotal: Decimal
    shipping_fee: Decimal
    discount_amount: Decimal
    shipping_address: dict
    billing_address: dict
    customer_notes: str | None
    administrator_notes: str | None
    updated_at: datetime
    items: list[OrderItemRead]


class OrderOverview(BaseModel):
    total: int
    pending: int
    confirmed: int
    processing: int
    shipped: int
    delivered: int
    cancelled: int
    total_value_ugx: Decimal
    total_value_usd: Decimal


class OrderPage(BaseModel):
    items: list[OrderSummary]
    total: int
    page: int
    per_page: int
    overview: OrderOverview
