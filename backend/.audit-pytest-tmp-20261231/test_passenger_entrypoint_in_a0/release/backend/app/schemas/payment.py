"""Validated administrative payment contracts; no gateway secrets are accepted."""

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, MISSING, StringConstraints, field_validator, model_validator

Currency = Literal["UGX", "USD"]
PaymentStatus = Literal["pending", "processing", "paid", "failed", "cancelled", "refunded", "partially_refunded"]
RefundStatus = Literal["pending", "completed", "failed", "cancelled"]
MethodType = Literal["mobile_money", "card", "bank_transfer", "cash_on_delivery"]
Provider = Literal["mtn", "airtel", "pesapal", "flutterwave", "manual", "unconfigured"]
PositiveId = Annotated[int, Field(gt=0)]
Amount = Annotated[Decimal, Field(gt=0, max_digits=14, decimal_places=2)]
Reference = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Notes = Annotated[str, StringConstraints(strip_whitespace=True, max_length=5000)]
Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=2000)]
Verification = Annotated[str, StringConstraints(strip_whitespace=True, min_length=8, max_length=2000)]


def validate_public_metadata(value: dict) -> dict:
    allowed = {"instructions", "merchant_label", "account_name", "account_number"}
    if not isinstance(value, dict) or set(value) - allowed:
        raise ValueError("Only public display metadata is allowed")
    if any(not isinstance(item, str) or len(item) > 500 for item in value.values()):
        raise ValueError("Public metadata values must be text of at most 500 characters")
    return value


class MethodCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{1,49}$")]
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=100)]
    provider: Provider
    method_type: MethodType
    description: Notes | None = None
    is_enabled: bool = True
    display_order: Annotated[int, Field(ge=0, le=2147483647)] = 0
    public_metadata: dict[str, str] = Field(default_factory=dict)

    @field_validator("public_metadata")
    @classmethod
    def public_only(cls, value):
        return validate_public_metadata(value)


class MethodUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=100)] | MISSING = MISSING
    description: Notes | None | MISSING = MISSING
    is_enabled: bool | MISSING = MISSING
    display_order: Annotated[int, Field(ge=0, le=2147483647)] | MISSING = MISSING
    public_metadata: dict[str, str] | MISSING = MISSING

    @field_validator("public_metadata")
    @classmethod
    def public_only(cls, value):
        return validate_public_metadata(value)


class MethodEnabled(BaseModel):
    model_config = ConfigDict(extra="forbid")
    is_enabled: bool


class MethodRead(MethodCreate):
    id: int
    created_at: datetime
    updated_at: datetime


class PaymentQuery(BaseModel):
    search: Annotated[str | None, Field(max_length=254)] = None
    order_id: PositiveId | None = None
    status: PaymentStatus | None = None
    method_id: PositiveId | None = None
    currency: Currency | None = None
    date_from: date | None = None
    date_to: date | None = None
    page: Annotated[int, Field(ge=1)] = 1
    per_page: Annotated[int, Field(ge=1, le=100)] = 20

    @model_validator(mode="after")
    def dates_in_order(self):
        if self.date_from and self.date_to and self.date_from > self.date_to:
            raise ValueError("date_from must not be later than date_to")
        return self


class PaymentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    order_id: PositiveId
    method_id: PositiveId
    amount: Amount
    currency: Currency
    provider_transaction_reference: Reference | None = None
    notes: Notes | None = None


class PaymentVerify(BaseModel):
    model_config = ConfigDict(extra="forbid")
    verification_notes: Verification
    provider_transaction_reference: Reference | None = None


class PaymentStatusChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["processing", "failed", "cancelled"]
    reason: Reason


class RefundCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    amount: Amount
    currency: Currency
    reason: Reason
    provider_refund_reference: Reference | None = None


class RefundVerify(BaseModel):
    model_config = ConfigDict(extra="forbid")
    verification_notes: Verification
    provider_refund_reference: Reference | None = None


class RefundStatusChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["failed", "cancelled"]
    reason: Reason


class RefundRead(BaseModel):
    id: int
    payment_id: int
    reference: str
    amount: Decimal
    currency: Currency
    reason: str
    status: RefundStatus
    provider_refund_reference: str | None
    verification_notes: str | None
    recorded_by: int
    verified_by: int | None
    created_at: datetime
    updated_at: datetime
    verified_at: datetime | None


class HistoryRead(BaseModel):
    id: int
    payment_id: int
    previous_status: str | None
    new_status: PaymentStatus
    changed_by: int
    reason: str | None
    created_at: datetime


class PaymentSummary(BaseModel):
    id: int
    reference: str
    order_id: int
    order_number: str
    customer_name: str
    method_id: int
    method_name: str
    amount: Decimal
    currency: Currency
    status: PaymentStatus
    provider_transaction_reference: str | None
    created_at: datetime


class PaymentRead(PaymentSummary):
    customer_email: str
    customer_phone: str | None
    source: Literal["manual", "gateway"]
    notes: str | None
    verification_notes: str | None
    recorded_by: int | None
    verified_by: int | None
    updated_at: datetime
    paid_at: datetime | None
    verified_at: datetime | None
    order_total: Decimal
    order_payment_status: str
    order_balance: Decimal
    refundable_amount: Decimal
    history: list[HistoryRead]
    refunds: list[RefundRead]


class PaymentPage(BaseModel):
    items: list[PaymentSummary]
    total: int
    page: int
    per_page: int


class RefundPage(BaseModel):
    items: list[RefundRead]
    total: int
    page: int
    per_page: int


class PaymentStats(BaseModel):
    total_payments: int
    pending_payments: int
    failed_payments: int
    total_paid_ugx: Decimal
    total_paid_usd: Decimal
    refunded_ugx: Decimal
    refunded_usd: Decimal


class OrderPaymentTotals(BaseModel):
    order_id: int
    currency: Currency
    order_total: Decimal
    gross_paid: Decimal
    refunded: Decimal
    net_paid: Decimal
    outstanding: Decimal
