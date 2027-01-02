"""Customer-safe checkout and order history contracts."""
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
from app.schemas.customer import AddressInput

Currency = Literal["UGX", "USD"]
PositiveId = Annotated[int, Field(gt=0)]


class CheckoutCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    shipping_address_id: PositiveId | None = None
    shipping_address: AddressInput | None = None
    billing_address_id: PositiveId | None = None
    billing_address: AddressInput | None = None
    save_new_addresses: bool = False
    delivery_provider_id: PositiveId | None = None
    payment_method_id: PositiveId | None = None
    currency: Currency
    idempotency_key: Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9_-]{16,64}$")]
    customer_notes: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] | None = None

    @model_validator(mode="after")
    def exactly_one_address_source(self):
        if (self.shipping_address_id is None) == (self.shipping_address is None):
            raise ValueError("Provide exactly one shipping address ID or new address")
        if (self.billing_address_id is None) == (self.billing_address is None):
            raise ValueError("Provide exactly one billing address ID or new address")
        return self


class DeliveryOption(BaseModel):
    id: int
    code: str
    name: str
    provider_type: Literal["local", "internal", "pickup", "external"]
    description: str | None
    shipping_fee: Decimal
    currency: Currency
    estimated_days: str | None
    instructions: str | None
    service_area: str | None


class PaymentOption(BaseModel):
    id: int
    code: str
    name: str
    method_type: Literal["mobile_money", "card", "bank_transfer", "cash_on_delivery"]
    description: str | None
    public_metadata: dict[str, str]


class CheckoutOptions(BaseModel):
    currency: Currency
    delivery_options: list[DeliveryOption]
    payment_methods: list[PaymentOption]


class CustomerOrderItem(BaseModel):
    id: int
    book_id: int | None
    book_title: str
    book_title_ti: str
    author: str
    author_ti: str
    book_cover_image_url: str | None
    book_format: Literal["physical", "ebook"]
    quantity: int
    unit_price: Decimal
    line_subtotal: Decimal


class CustomerDelivery(BaseModel):
    reference: str
    provider_name: str
    provider_type: Literal["local", "internal", "pickup", "external"]
    status: str
    tracking_number: str | None
    tracking_url: str | None
    estimated_delivery_date: date | None
    shipped_at: datetime | None
    delivered_at: datetime | None
    shipping_fee: Decimal
    currency: Currency
    timeline: list["CustomerDeliveryEvent"]


class CustomerDeliveryEvent(BaseModel):
    previous_status: str | None
    status: str
    created_at: datetime


class CustomerPayment(BaseModel):
    reference: str
    method_name: str
    method_type: Literal["mobile_money", "card", "bank_transfer", "cash_on_delivery"]
    status: str
    amount: Decimal
    currency: Currency
    instructions: str | None


class CustomerOrderRead(BaseModel):
    order_number: str
    status: str
    payment_status: str
    fulfillment_status: str
    currency: Currency
    subtotal: Decimal
    shipping_fee: Decimal
    discount_amount: Decimal
    total_amount: Decimal
    customer_notes: str | None
    shipping_address: dict
    billing_address: dict
    created_at: datetime
    items: list[CustomerOrderItem]
    delivery: CustomerDelivery | None
    payments: list[CustomerPayment]


class CustomerOrderSummary(BaseModel):
    order_number: str
    status: str
    payment_status: str
    currency: Currency
    total_amount: Decimal
    created_at: datetime
    item_count: int
