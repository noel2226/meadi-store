"""Order history keeps prices, contacts, addresses, and book details as snapshots."""

from datetime import UTC, datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import CheckConstraint, Column, DateTime, JSON, Numeric, String, Text, UniqueConstraint
from sqlmodel import Field, Relationship, SQLModel


ORDER_STATUSES = ("pending", "confirmed", "processing", "ready_for_shipment", "shipped", "delivered", "cancelled")
PAYMENT_STATUSES = ("unpaid", "pending", "paid", "failed", "refunded", "partially_refunded")
FULFILLMENT_STATUSES = ("pending", "processing", "ready_for_shipment", "shipped", "delivered", "cancelled")


class Order(SQLModel, table=True):
    __tablename__ = "order_record"
    __table_args__ = (
        UniqueConstraint("order_number", name="uq_order_record_number"),
        UniqueConstraint("customer_id", "checkout_key", name="uq_order_customer_checkout_key"),
        CheckConstraint("status IN ('pending','confirmed','processing','ready_for_shipment','shipped','delivered','cancelled')", name="ck_order_status"),
        CheckConstraint("payment_status IN ('unpaid','pending','paid','failed','refunded','partially_refunded')", name="ck_order_payment_status"),
        CheckConstraint("fulfillment_status IN ('pending','processing','ready_for_shipment','shipped','delivered','cancelled')", name="ck_order_fulfillment_status"),
        CheckConstraint("currency IN ('UGX','USD')", name="ck_order_currency"),
        CheckConstraint("subtotal >= 0 AND shipping_fee >= 0 AND discount_amount >= 0 AND total_amount >= 0 AND discount_amount <= subtotal + shipping_fee", name="ck_order_amounts"),
        CheckConstraint("total_amount = subtotal + shipping_fee - discount_amount", name="ck_order_total"),
    )

    id: int | None = Field(default=None, primary_key=True)
    order_number: str = Field(max_length=32)
    customer_id: int = Field(foreign_key="customer.account_id", ondelete="RESTRICT", index=True)
    checkout_key: str | None = Field(default=None, max_length=64)
    status: str = Field(default="pending", sa_type=String(20), index=True)
    payment_status: str = Field(default="unpaid", sa_type=String(20), index=True)
    fulfillment_status: str = Field(default="pending", sa_type=String(20))
    inventory_deducted: bool = False
    subtotal: Decimal = Field(sa_column=Column(Numeric(14, 2), nullable=False))
    shipping_fee: Decimal = Field(sa_column=Column(Numeric(14, 2), nullable=False))
    discount_amount: Decimal = Field(sa_column=Column(Numeric(14, 2), nullable=False))
    total_amount: Decimal = Field(sa_column=Column(Numeric(14, 2), nullable=False))
    currency: str = Field(sa_type=String(3))
    customer_name: str = Field(max_length=254)
    customer_email: str = Field(max_length=254)
    customer_phone: str | None = Field(default=None, max_length=32)
    shipping_address: dict = Field(sa_type=JSON)
    billing_address: dict = Field(sa_type=JSON)
    customer_notes: str | None = Field(default=None, sa_type=Text)
    administrator_notes: str | None = Field(default=None, sa_type=Text)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC), sa_type=DateTime(timezone=True), index=True)
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC), sa_type=DateTime(timezone=True))

    customer: "Customer" = Relationship(back_populates="orders")
    items: list["OrderItem"] = Relationship(back_populates="order")
    payments: list["Payment"] = Relationship(back_populates="order")
    delivery: Optional["Delivery"] = Relationship(back_populates="order", sa_relationship_kwargs={"uselist": False})


class OrderItem(SQLModel, table=True):
    __tablename__ = "order_item"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="ck_order_item_quantity"),
        CheckConstraint("unit_price >= 0 AND line_subtotal >= 0", name="ck_order_item_amounts"),
        CheckConstraint("line_subtotal = unit_price * quantity", name="ck_order_item_total"),
        CheckConstraint("currency IN ('UGX','USD')", name="ck_order_item_currency"),
        CheckConstraint("book_format IN ('physical','ebook')", name="ck_order_item_format"),
    )

    id: int | None = Field(default=None, primary_key=True)
    order_id: int = Field(foreign_key="order_record.id", ondelete="RESTRICT", index=True)
    book_id: int | None = Field(default=None, foreign_key="book.id", ondelete="SET NULL", index=True)
    book_title: str = Field(max_length=255)
    book_title_ti: str = Field(max_length=255)
    author: str = Field(max_length=255)
    author_ti: str = Field(max_length=255)
    book_cover_image_url: str | None = Field(default=None, max_length=2048)
    book_format: str = Field(sa_type=String(8))
    quantity: int
    unit_price: Decimal = Field(sa_column=Column(Numeric(14, 2), nullable=False))
    currency: str = Field(sa_type=String(3))
    line_subtotal: Decimal = Field(sa_column=Column(Numeric(14, 2), nullable=False))

    order: Order = Relationship(back_populates="items")
    book: Optional["Book"] = Relationship(back_populates="order_items")
