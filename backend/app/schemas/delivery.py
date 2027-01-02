"""Validated administrator delivery and provider contracts."""

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, HttpUrl, MISSING, StringConstraints, field_validator, model_validator

DeliveryStatus = Literal["pending", "preparing", "ready_for_pickup", "shipped", "in_transit",
                         "out_for_delivery", "delivered", "failed", "returned", "cancelled"]
ProviderType = Literal["local", "internal", "pickup", "external"]
Currency = Literal["UGX", "USD"]
PositiveId = Annotated[int, Field(gt=0)]
Money = Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=2)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Short = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Phone = Annotated[str, StringConstraints(strip_whitespace=True, min_length=7, max_length=32,
                                          pattern=r"^[+0-9() .-]+$")]
Notes = Annotated[str, StringConstraints(strip_whitespace=True, max_length=5000)]
Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=2000)]
Tracking = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


def public_metadata_only(value: dict) -> dict:
    allowed = {"instructions", "service_area", "estimated_days", "tracking_url"}
    if not isinstance(value, dict) or set(value) - allowed:
        raise ValueError("Only public display metadata is allowed")
    if any(not isinstance(item, str) or len(item) > 500 for item in value.values()):
        raise ValueError("Public metadata values must be text of at most 500 characters")
    return value


class ProviderCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{1,49}$")]
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=100)]
    provider_type: ProviderType
    description: Notes | None = None
    contact_phone: Phone | None = None
    contact_email: EmailStr | None = None
    website: HttpUrl | None = None
    is_enabled: bool = True
    display_order: Annotated[int, Field(ge=0, le=2147483647)] = 0
    public_metadata: dict[str, str] = Field(default_factory=dict)
    shipping_fee_ugx: Money | None = None
    shipping_fee_usd: Money | None = None

    @field_validator("public_metadata")
    @classmethod
    def public_only(cls, value):
        return public_metadata_only(value)


class ProviderUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=100)] | MISSING = MISSING
    provider_type: ProviderType | MISSING = MISSING
    description: Notes | None | MISSING = MISSING
    contact_phone: Phone | None | MISSING = MISSING
    contact_email: EmailStr | None | MISSING = MISSING
    website: HttpUrl | None | MISSING = MISSING
    is_enabled: bool | MISSING = MISSING
    display_order: Annotated[int, Field(ge=0, le=2147483647)] | MISSING = MISSING
    public_metadata: dict[str, str] | MISSING = MISSING
    shipping_fee_ugx: Money | None | MISSING = MISSING
    shipping_fee_usd: Money | None | MISSING = MISSING

    @field_validator("public_metadata")
    @classmethod
    def public_only(cls, value):
        return public_metadata_only(value)


class ProviderRead(ProviderCreate):
    id: int
    created_at: datetime
    updated_at: datetime


class ProviderDeleteResult(BaseModel):
    deleted: bool
    provider: ProviderRead | None


class AddressSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")
    recipient_name: Name
    phone: Phone
    country: Short
    region: Short
    city: Short
    district: Short | None = None
    street_address: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
    postal_code: Annotated[str, StringConstraints(strip_whitespace=True, max_length=32)] | None = None
    address_type: Literal["home", "work", "other"] = "home"


class DeliveryCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    order_id: PositiveId
    provider_id: PositiveId
    tracking_number: Tracking | None = None
    recipient_name: Name | None = None
    recipient_phone: Phone | None = None
    address_snapshot: AddressSnapshot | None = None
    shipping_fee: Money | None = None
    currency: Currency | None = None
    estimated_delivery_date: date | None = None
    delivery_notes: Notes | None = None
    administrator_notes: Notes | None = None


class DeliveryUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider_id: PositiveId | MISSING = MISSING
    tracking_number: Tracking | None | MISSING = MISSING
    estimated_delivery_date: date | None | MISSING = MISSING
    delivery_notes: Notes | None | MISSING = MISSING
    administrator_notes: Notes | None | MISSING = MISSING
    recipient_name: Name | MISSING = MISSING
    recipient_phone: Phone | MISSING = MISSING
    address_snapshot: AddressSnapshot | MISSING = MISSING
    address_correction_reason: Reason | MISSING = MISSING

    @model_validator(mode="after")
    def require_correction_reason(self):
        changed = set(self.model_fields_set)
        if changed.intersection({"address_snapshot", "recipient_name", "recipient_phone"}) and "address_correction_reason" not in changed:
            raise ValueError("A reason is required to correct delivery contact or address")
        if "address_correction_reason" in changed and not changed.intersection({"address_snapshot", "recipient_name", "recipient_phone"}):
            raise ValueError("A correction reason requires an address or contact change")
        return self


class DeliveryStatusUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: DeliveryStatus
    reason: Reason | None = None


class DeliveryQuery(BaseModel):
    search: Annotated[str | None, Field(max_length=254)] = None
    status: DeliveryStatus | None = None
    provider_id: PositiveId | None = None
    date_from: date | None = None
    date_to: date | None = None
    sort_by: Literal["created_at", "estimated_delivery_date", "status"] = "created_at"
    sort_direction: Literal["asc", "desc"] = "desc"
    page: Annotated[int, Field(ge=1)] = 1
    per_page: Annotated[int, Field(ge=1, le=100)] = 20

    @model_validator(mode="after")
    def dates_in_order(self):
        if self.date_from and self.date_to and self.date_from > self.date_to:
            raise ValueError("date_from must not be later than date_to")
        return self


class HistoryRead(BaseModel):
    id: int
    delivery_id: int
    previous_status: DeliveryStatus | None
    new_status: DeliveryStatus
    changed_by: int
    reason: str | None
    created_at: datetime


class DeliverySummary(BaseModel):
    id: int
    reference: str
    order_id: int
    order_number: str
    customer_name: str
    provider_id: int
    provider_name: str
    tracking_number: str | None
    status: DeliveryStatus
    estimated_delivery_date: date | None
    created_at: datetime


class DeliveryRead(DeliverySummary):
    recipient_name: str
    recipient_phone: str
    address_snapshot: AddressSnapshot
    shipping_fee: Decimal
    currency: Currency
    shipped_at: datetime | None
    delivered_at: datetime | None
    delivery_notes: str | None
    administrator_notes: str | None
    created_by: int
    updated_by: int
    updated_at: datetime
    order_status: str
    order_fulfillment_status: str
    order_payment_status: str
    customer_email: str
    provider_type: ProviderType
    history: list[HistoryRead]


class DeliveryPage(BaseModel):
    items: list[DeliverySummary]
    total: int
    page: int
    per_page: int
