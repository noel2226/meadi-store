"""Delivery records retain their own shipping snapshot and status audit trail."""

from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, Column, DateTime, JSON, Numeric, String, Text, UniqueConstraint
from sqlmodel import Field, Relationship, SQLModel


class DeliveryProvider(SQLModel, table=True):
    __tablename__ = "delivery_provider"
    __table_args__ = (
        UniqueConstraint("code", name="uq_delivery_provider_code"),
        CheckConstraint("provider_type IN ('local','internal','pickup','external')", name="ck_delivery_provider_type"),
        CheckConstraint("display_order >= 0", name="ck_delivery_provider_order"),
        CheckConstraint("(shipping_fee_ugx IS NULL OR shipping_fee_ugx >= 0) AND (shipping_fee_usd IS NULL OR shipping_fee_usd >= 0)", name="ck_delivery_provider_fees"),
    )

    id: int | None = Field(default=None, primary_key=True)
    code: str = Field(max_length=50)
    name: str = Field(max_length=100)
    provider_type: str = Field(sa_type=String(8))
    description: str | None = Field(default=None, sa_type=Text)
    contact_phone: str | None = Field(default=None, max_length=32)
    contact_email: str | None = Field(default=None, max_length=254)
    website: str | None = Field(default=None, max_length=2048)
    is_enabled: bool = True
    display_order: int = 0
    public_metadata: dict = Field(default_factory=dict, sa_type=JSON)
    shipping_fee_ugx: Decimal | None = Field(default=None, sa_column=Column(Numeric(14, 2), nullable=True))
    shipping_fee_usd: Decimal | None = Field(default=None, sa_column=Column(Numeric(14, 2), nullable=True))
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC), sa_type=DateTime(timezone=True))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC), sa_type=DateTime(timezone=True))
    deliveries: list["Delivery"] = Relationship(back_populates="provider")


class Delivery(SQLModel, table=True):
    __tablename__ = "delivery"
    __table_args__ = (
        UniqueConstraint("reference", name="uq_delivery_reference"),
        UniqueConstraint("order_id", name="uq_delivery_order"),
        UniqueConstraint("provider_id", "tracking_number", name="uq_delivery_provider_tracking"),
        CheckConstraint("status IN ('pending','preparing','ready_for_pickup','shipped','in_transit','out_for_delivery','delivered','failed','returned','cancelled')", name="ck_delivery_status"),
        CheckConstraint("shipping_fee >= 0", name="ck_delivery_shipping_fee"),
        CheckConstraint("currency IN ('UGX','USD')", name="ck_delivery_currency"),
        CheckConstraint("delivered_at IS NULL OR shipped_at IS NOT NULL", name="ck_delivery_dates"),
    )

    id: int | None = Field(default=None, primary_key=True)
    reference: str = Field(max_length=40)
    order_id: int = Field(foreign_key="order_record.id", ondelete="RESTRICT", index=True)
    provider_id: int = Field(foreign_key="delivery_provider.id", ondelete="RESTRICT", index=True)
    tracking_number: str | None = Field(default=None, max_length=120)
    status: str = Field(default="pending", sa_type=String(20), index=True)
    recipient_name: str = Field(max_length=200)
    recipient_phone: str = Field(max_length=32)
    address_snapshot: dict = Field(sa_type=JSON)
    shipping_fee: Decimal = Field(sa_column=Column(Numeric(14, 2), nullable=False))
    currency: str = Field(sa_type=String(3))
    estimated_delivery_date: date | None = None
    shipped_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))
    delivered_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))
    delivery_notes: str | None = Field(default=None, sa_type=Text)
    administrator_notes: str | None = Field(default=None, sa_type=Text)
    created_by: int = Field(foreign_key="meadi_account.id", ondelete="RESTRICT")
    updated_by: int = Field(foreign_key="meadi_account.id", ondelete="RESTRICT")
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC), sa_type=DateTime(timezone=True), index=True)
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC), sa_type=DateTime(timezone=True))

    order: "Order" = Relationship(back_populates="delivery")
    provider: DeliveryProvider = Relationship(back_populates="deliveries")
    history: list["DeliveryStatusHistory"] = Relationship(back_populates="delivery")


class DeliveryStatusHistory(SQLModel, table=True):
    __tablename__ = "delivery_status_history"
    __table_args__ = (
        CheckConstraint("new_status IN ('pending','preparing','ready_for_pickup','shipped','in_transit','out_for_delivery','delivered','failed','returned','cancelled')", name="ck_delivery_history_status"),
    )

    id: int | None = Field(default=None, primary_key=True)
    delivery_id: int = Field(foreign_key="delivery.id", ondelete="RESTRICT", index=True)
    previous_status: str | None = Field(default=None, sa_type=String(20))
    new_status: str = Field(sa_type=String(20))
    changed_by: int = Field(foreign_key="meadi_account.id", ondelete="RESTRICT")
    reason: str | None = Field(default=None, sa_type=Text)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC), sa_type=DateTime(timezone=True), index=True)
    delivery: Delivery = Relationship(back_populates="history")
