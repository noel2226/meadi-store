"""Public and administrator newsletter contracts without credential fields."""
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.auth import AccountEmail


class NewsletterSubscribe(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: AccountEmail
    consent: bool

    @field_validator("consent")
    @classmethod
    def require_explicit_consent(cls, value):
        if value is not True:
            raise ValueError("Consent is required to subscribe.")
        return value


class NewsletterUnsubscribe(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: Annotated[str, Field(min_length=32, max_length=128)]


class NewsletterAcknowledgement(BaseModel):
    message: str


class NewsletterActionResult(BaseModel):
    status: Literal["subscribed", "already_confirmed", "expired", "invalid", "unsubscribed"]


class SubscriberQuery(BaseModel):
    search: Annotated[str | None, Field(max_length=254)] = None
    status: Literal["pending", "subscribed", "unsubscribed"] | None = None
    page: Annotated[int, Field(ge=1)] = 1
    per_page: Annotated[int, Field(ge=1, le=100)] = 20


class NewsletterSubscriberRead(BaseModel):
    id: int
    email: str
    status: Literal["pending", "subscribed", "unsubscribed"]
    consent_at: datetime
    created_at: datetime
    updated_at: datetime
    confirmed_at: datetime | None
    unsubscribed_at: datetime | None


class NewsletterSubscriberDetail(NewsletterSubscriberRead):
    history: list["NewsletterEventRead"]


class NewsletterEventRead(BaseModel):
    event_type: str
    created_at: datetime


class NewsletterStats(BaseModel):
    total: int
    subscribed: int
    pending: int
    unsubscribed: int


class NewsletterSubscriberPage(BaseModel):
    items: list[NewsletterSubscriberRead]
    total: int
    page: int
    per_page: int
    stats: NewsletterStats
