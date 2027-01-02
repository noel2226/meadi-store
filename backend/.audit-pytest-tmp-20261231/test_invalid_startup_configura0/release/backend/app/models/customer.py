"""Customer details extend existing accounts without duplicating credentials."""

from datetime import UTC, datetime
from typing import Literal

from sqlalchemy import CheckConstraint, DateTime, Index, String, text
from sqlmodel import Field, Relationship, SQLModel


class Customer(SQLModel, table=True):
    __tablename__ = "customer"
    __table_args__ = (CheckConstraint("status IN ('active', 'suspended', 'deactivated')", name="ck_customer_status"),)

    account_id: int = Field(primary_key=True, foreign_key="meadi_account.id", ondelete="RESTRICT")
    first_name: str | None = Field(default=None, max_length=100)
    last_name: str | None = Field(default=None, max_length=100)
    phone: str | None = Field(default=None, max_length=32)
    status: Literal["active", "suspended", "deactivated"] = Field(default="active", sa_type=String(11))
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC), sa_type=DateTime(timezone=True))
    registration_date_known: bool = True
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC), sa_type=DateTime(timezone=True))
    last_login_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))
    account: "Account" = Relationship(back_populates="customer")
    addresses: list["CustomerAddress"] = Relationship(back_populates="customer")
    orders: list["Order"] = Relationship(back_populates="customer")


class CustomerAddress(SQLModel, table=True):
    __tablename__ = "customer_address"
    __table_args__ = (
        CheckConstraint("address_type IN ('home', 'work', 'other')", name="ck_customer_address_type"),
        Index("ix_customer_address_shipping_default", "customer_id", unique=True,
              postgresql_where=text("is_default_shipping"), sqlite_where=text("is_default_shipping")),
        Index("ix_customer_address_billing_default", "customer_id", unique=True,
              postgresql_where=text("is_default_billing"), sqlite_where=text("is_default_billing")),
    )

    id: int | None = Field(default=None, primary_key=True)
    customer_id: int = Field(foreign_key="customer.account_id", ondelete="RESTRICT", index=True)
    recipient_name: str = Field(max_length=200)
    phone: str = Field(max_length=32)
    country: str = Field(max_length=100)
    region: str = Field(max_length=100)
    city: str = Field(max_length=100)
    district: str | None = Field(default=None, max_length=100)
    street_address: str = Field(max_length=255)
    postal_code: str | None = Field(default=None, max_length=32)
    address_type: Literal["home", "work", "other"] = Field(default="home", sa_type=String(5))
    is_default_shipping: bool = False
    is_default_billing: bool = False
    customer: Customer = Relationship(back_populates="addresses")
