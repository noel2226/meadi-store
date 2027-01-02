"""Voluntary newsletter subscriptions, confirmation delivery and audit history."""

from datetime import UTC, datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, UniqueConstraint
from sqlmodel import Field, Relationship, SQLModel


class NewsletterSubscriber(SQLModel, table=True):
    __tablename__ = "newsletter_subscriber"
    __table_args__ = (
        UniqueConstraint("email", name="uq_newsletter_subscriber_email"),
        UniqueConstraint("confirmation_token_hash", name="uq_newsletter_confirmation_hash"),
        UniqueConstraint("unsubscribe_token_hash", name="uq_newsletter_unsubscribe_hash"),
        CheckConstraint("status IN ('pending','subscribed','unsubscribed')", name="ck_newsletter_subscriber_status"),
        CheckConstraint("delivery_attempts >= 0", name="ck_newsletter_delivery_attempts"),
        Index("ix_newsletter_subscriber_status_created", "status", "created_at"),
    )

    id: int | None = Field(default=None, primary_key=True)
    email: str = Field(max_length=254)
    status: str = Field(default="pending", sa_type=String(16), index=True)
    confirmation_token_hash: str | None = Field(default=None, max_length=64)
    confirmation_nonce: str | None = Field(default=None, max_length=64)
    confirmation_expires_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))
    confirmed_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))
    unsubscribe_token_hash: str | None = Field(default=None, max_length=64)
    unsubscribe_nonce: str | None = Field(default=None, max_length=64)
    unsubscribed_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))
    consent_at: datetime = Field(default_factory=lambda: datetime.now(UTC), sa_type=DateTime(timezone=True))
    confirmation_delivery_due_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), index=True)
    confirmation_sent_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))
    delivery_attempts: int = 0
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC), sa_type=DateTime(timezone=True), index=True)
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC), sa_type=DateTime(timezone=True))

    events: list["NewsletterSubscriptionEvent"] = Relationship(back_populates="subscriber")


class NewsletterSubscriptionEvent(SQLModel, table=True):
    __tablename__ = "newsletter_subscription_event"
    __table_args__ = (
        CheckConstraint("event_type IN ('pending','subscribed','unsubscribed')", name="ck_newsletter_event_type"),
        Index("ix_newsletter_event_subscriber_created", "subscriber_id", "created_at"),
    )

    id: int | None = Field(default=None, primary_key=True)
    subscriber_id: int = Field(foreign_key="newsletter_subscriber.id", ondelete="RESTRICT", index=True)
    event_type: str = Field(sa_type=String(16))
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC), sa_type=DateTime(timezone=True), index=True)

    subscriber: NewsletterSubscriber = Relationship(back_populates="events")
