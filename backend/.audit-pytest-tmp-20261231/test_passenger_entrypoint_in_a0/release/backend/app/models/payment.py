"""Manual payment ledger; gateway credentials never belong in these tables."""

from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, Column, DateTime, JSON, Numeric, String, Text, UniqueConstraint
from sqlmodel import Field, Relationship, SQLModel


class PaymentMethod(SQLModel, table=True):
    __tablename__ = "payment_method"
    __table_args__ = (
        UniqueConstraint("code", name="uq_payment_method_code"),
        CheckConstraint("method_type IN ('mobile_money','card','bank_transfer','cash_on_delivery')", name="ck_payment_method_type"),
        CheckConstraint("display_order >= 0", name="ck_payment_method_display_order"),
    )

    id: int | None = Field(default=None, primary_key=True)
    code: str = Field(max_length=50)
    name: str = Field(max_length=100)
    provider: str = Field(max_length=32)
    method_type: str = Field(sa_type=String(20))
    description: str | None = Field(default=None, sa_type=Text)
    is_enabled: bool = True
    display_order: int = 0
    public_metadata: dict = Field(default_factory=dict, sa_type=JSON)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC), sa_type=DateTime(timezone=True))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC), sa_type=DateTime(timezone=True))
    payments: list["Payment"] = Relationship(back_populates="method")


class Payment(SQLModel, table=True):
    __tablename__ = "payment"
    __table_args__ = (
        UniqueConstraint("reference", name="uq_payment_reference"),
        UniqueConstraint("method_id", "provider_transaction_reference", name="uq_payment_method_transaction"),
        CheckConstraint("amount > 0", name="ck_payment_amount_positive"),
        CheckConstraint("currency IN ('UGX','USD')", name="ck_payment_currency"),
        CheckConstraint("status IN ('pending','processing','paid','failed','cancelled','refunded','partially_refunded')", name="ck_payment_status"),
        CheckConstraint("source IN ('manual','gateway')", name="ck_payment_source"),
    )

    id: int | None = Field(default=None, primary_key=True)
    reference: str = Field(max_length=40)
    order_id: int = Field(foreign_key="order_record.id", ondelete="RESTRICT", index=True)
    method_id: int = Field(foreign_key="payment_method.id", ondelete="RESTRICT", index=True)
    amount: Decimal = Field(sa_column=Column(Numeric(14, 2), nullable=False))
    currency: str = Field(sa_type=String(3))
    status: str = Field(default="pending", sa_type=String(20), index=True)
    source: str = Field(default="manual", sa_type=String(8))
    provider_transaction_reference: str | None = Field(default=None, max_length=120)
    notes: str | None = Field(default=None, sa_type=Text)
    verification_notes: str | None = Field(default=None, sa_type=Text)
    recorded_by: int | None = Field(default=None, foreign_key="meadi_account.id", ondelete="RESTRICT")
    verified_by: int | None = Field(default=None, foreign_key="meadi_account.id", ondelete="RESTRICT")
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC), sa_type=DateTime(timezone=True), index=True)
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC), sa_type=DateTime(timezone=True))
    paid_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))
    verified_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))

    order: "Order" = Relationship(back_populates="payments")
    method: PaymentMethod = Relationship(back_populates="payments")
    refunds: list["PaymentRefund"] = Relationship(back_populates="payment")
    history: list["PaymentStatusHistory"] = Relationship(back_populates="payment")


class PaymentRefund(SQLModel, table=True):
    __tablename__ = "payment_refund"
    __table_args__ = (
        UniqueConstraint("reference", name="uq_payment_refund_reference"),
        CheckConstraint("amount > 0", name="ck_payment_refund_amount_positive"),
        CheckConstraint("currency IN ('UGX','USD')", name="ck_payment_refund_currency"),
        CheckConstraint("status IN ('pending','completed','failed','cancelled')", name="ck_payment_refund_status"),
    )

    id: int | None = Field(default=None, primary_key=True)
    payment_id: int = Field(foreign_key="payment.id", ondelete="RESTRICT", index=True)
    reference: str = Field(max_length=40)
    amount: Decimal = Field(sa_column=Column(Numeric(14, 2), nullable=False))
    currency: str = Field(sa_type=String(3))
    reason: str = Field(sa_type=Text)
    status: str = Field(default="pending", sa_type=String(10), index=True)
    provider_refund_reference: str | None = Field(default=None, max_length=120)
    verification_notes: str | None = Field(default=None, sa_type=Text)
    recorded_by: int = Field(foreign_key="meadi_account.id", ondelete="RESTRICT")
    verified_by: int | None = Field(default=None, foreign_key="meadi_account.id", ondelete="RESTRICT")
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC), sa_type=DateTime(timezone=True), index=True)
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC), sa_type=DateTime(timezone=True))
    verified_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))
    payment: Payment = Relationship(back_populates="refunds")


class PaymentStatusHistory(SQLModel, table=True):
    __tablename__ = "payment_status_history"
    __table_args__ = (
        CheckConstraint("new_status IN ('pending','processing','paid','failed','cancelled','refunded','partially_refunded')", name="ck_payment_history_new_status"),
    )

    id: int | None = Field(default=None, primary_key=True)
    payment_id: int = Field(foreign_key="payment.id", ondelete="RESTRICT", index=True)
    previous_status: str | None = Field(default=None, sa_type=String(20))
    new_status: str = Field(sa_type=String(20))
    changed_by: int = Field(foreign_key="meadi_account.id", ondelete="RESTRICT")
    reason: str | None = Field(default=None, sa_type=Text)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC), sa_type=DateTime(timezone=True), index=True)
    payment: Payment = Relationship(back_populates="history")
