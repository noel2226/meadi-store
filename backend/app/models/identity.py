from datetime import datetime
from typing import Literal, Optional

from sqlalchemy import CheckConstraint, DateTime, String, UniqueConstraint
from sqlmodel import Field, Relationship, SQLModel


class Account(SQLModel, table=True):
    __tablename__ = "meadi_account"
    __table_args__ = (
        UniqueConstraint("username", name="uq_meadi_account_username"),
        UniqueConstraint("email", name="uq_meadi_account_email"),
        CheckConstraint("role IN ('customer', 'admin')", name="ck_meadi_account_role"),
    )

    id: int | None = Field(default=None, primary_key=True)
    username: str | None = Field(default=None, max_length=64)
    email: str | None = Field(default=None, max_length=254)
    password_hash: str = Field(max_length=255, repr=False)
    role: Literal["customer", "admin"] = Field(default="customer", sa_type=String(8))
    is_active: bool = True
    email_verified: bool = Field(default=False)
    failed_attempts: int = 0
    locked_until: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))
    customer: Optional["Customer"] = Relationship(back_populates="account", sa_relationship_kwargs={"uselist": False})


class AccessSession(SQLModel, table=True):
    __tablename__ = "access_session"

    token_digest: str = Field(primary_key=True, max_length=64, repr=False)
    account_id: int = Field(foreign_key="meadi_account.id", ondelete="CASCADE", index=True)
    expires_at: datetime = Field(sa_type=DateTime(timezone=True))


class PasswordReset(SQLModel, table=True):
    __tablename__ = "password_reset"

    account_id: int = Field(primary_key=True, foreign_key="meadi_account.id", ondelete="CASCADE")
    requested_at: datetime = Field(sa_type=DateTime(timezone=True))
    next_delivery_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), index=True)
    delivery_attempts: int = 0
    code_digest: str | None = Field(default=None, max_length=64, repr=False)
    expires_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))
    failed_attempts: int = 0


class EmailVerification(SQLModel, table=True):
    __tablename__ = "email_verification"

    account_id: int = Field(primary_key=True, foreign_key="meadi_account.id", ondelete="CASCADE")
    requested_at: datetime = Field(sa_type=DateTime(timezone=True))
    next_delivery_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), index=True)
    delivery_attempts: int = 0
    code_digest: str | None = Field(default=None, max_length=64, repr=False)
    expires_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))
    failed_attempts: int = 0


class ResetRateLimit(SQLModel, table=True):
    __tablename__ = "reset_rate_limit"

    key: str = Field(primary_key=True, max_length=64)
    hits: int
    expires_at: datetime = Field(sa_type=DateTime(timezone=True), index=True)
