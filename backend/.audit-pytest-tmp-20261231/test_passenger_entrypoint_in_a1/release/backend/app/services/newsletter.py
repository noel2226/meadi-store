"""Double-opt-in newsletter subscriptions and an authenticated admin view."""
import base64
import csv
import hashlib
import hmac
import io
import logging
import secrets
from datetime import UTC, datetime, timedelta

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, col, select

from app.core.config import Settings
from app.core.mail import MailDeliveryError, send_newsletter_confirmation
from app.models.identity import ResetRateLimit
from app.models.newsletter import NewsletterSubscriber, NewsletterSubscriptionEvent
from app.schemas.newsletter import (NewsletterEventRead, NewsletterStats, NewsletterSubscriberDetail,
                                    NewsletterSubscriberPage, NewsletterSubscriberRead)

logger = logging.getLogger("meadi.newsletter")
CONFIRM_TTL = timedelta(hours=24)
RATE_WINDOW = timedelta(hours=1)
SOURCE_LIMIT = 20
EMAIL_LIMIT = 5
MAX_DELIVERY_ATTEMPTS = 5
DELIVERY_BACKOFF = timedelta(minutes=5)
DELIVERY_LEASE = timedelta(minutes=5)


class NewsletterError(Exception):
    def __init__(self, message: str, status: int = 400):
        self.message = message
        self.status = status
        super().__init__(message)


def _now():
    return datetime.now(UTC)


def _utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=value.tzinfo or UTC).astimezone(UTC)


def _secret(settings: Settings) -> bytes:
    if not settings.newsletter_token_secret:
        raise NewsletterError("Newsletter confirmation is temporarily unavailable.", 503)
    return settings.newsletter_token_secret.get_secret_value().encode("utf-8")


def _token(settings: Settings, purpose: str, subscriber_id: int, nonce: str) -> str:
    payload = f"meadi-newsletter:{purpose}:v1:{subscriber_id}:{nonce}".encode("ascii")
    raw = hmac.new(_secret(settings), payload, hashlib.sha256).digest()
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def _rate_key(kind: str, value: str) -> str:
    digest = hashlib.sha256(value.encode("utf-8")).hexdigest()
    return f"newsletter-{kind}:{digest[:47]}"[:64]


def _consume_quota(session: Session, key: str, limit: int) -> bool:
    now = _now()
    row = session.exec(select(ResetRateLimit).where(ResetRateLimit.key == key).with_for_update()).one_or_none()
    if row is None:
        row = ResetRateLimit(key=key, hits=0, expires_at=now + RATE_WINDOW)
        session.add(row)
        try:
            session.flush()
        except IntegrityError:
            session.rollback()
            row = session.exec(select(ResetRateLimit).where(ResetRateLimit.key == key).with_for_update()).one_or_none()
            if row is None:
                return False
    if row.expires_at.replace(tzinfo=row.expires_at.tzinfo or UTC) <= now:
        row.hits = 0
        row.expires_at = now + RATE_WINDOW
    allowed = row.hits < limit
    row.hits += 1
    session.commit()
    return allowed


def _new_pending(row: NewsletterSubscriber, settings: Settings, *, new_consent: bool) -> None:
    row.status = "pending"
    row.confirmation_nonce = secrets.token_urlsafe(32)
    row.unsubscribe_nonce = secrets.token_urlsafe(32)
    row.confirmation_token_hash = _token_hash(_token(settings, "confirm", row.id, row.confirmation_nonce))
    row.unsubscribe_token_hash = _token_hash(_token(settings, "unsubscribe", row.id, row.unsubscribe_nonce))
    row.confirmation_expires_at = _now() + CONFIRM_TTL
    row.confirmed_at = None
    row.unsubscribed_at = None
    row.confirmation_delivery_due_at = _now()
    row.confirmation_sent_at = None
    row.delivery_attempts = 0
    if new_consent:
        row.consent_at = _now()
    row.updated_at = _now()


def subscribe(session: Session, settings: Settings, email: str, remote_addr: str) -> int:
    normalized = email.strip().lower()
    if not _consume_quota(session, _rate_key("source", remote_addr or "unknown"), SOURCE_LIMIT):
        raise NewsletterError("Too many subscription requests. Please try again later.", 429)
    if not _consume_quota(session, _rate_key("email", normalized), EMAIL_LIMIT):
        raise NewsletterError("Too many subscription requests. Please try again later.", 429)
    row = session.exec(select(NewsletterSubscriber).where(NewsletterSubscriber.email == normalized)
                       .with_for_update()).one_or_none()
    created = row is None
    if row is None:
        row = NewsletterSubscriber(email=normalized, status="pending", consent_at=_now())
        session.add(row)
        try:
            session.flush()
        except IntegrityError:
            session.rollback()
            row = session.exec(select(NewsletterSubscriber).where(NewsletterSubscriber.email == normalized)
                               .with_for_update()).one_or_none()
            if row is None:
                raise NewsletterError("Subscription could not be processed. Please try again.", 409)
            created = False
    if row.status == "subscribed":
        session.commit()
        return row.id
    if created or row.status == "unsubscribed" or row.confirmation_expires_at is None \
            or row.confirmation_expires_at.replace(tzinfo=row.confirmation_expires_at.tzinfo or UTC) <= _now():
        _new_pending(row, settings, new_consent=True)
        session.add(NewsletterSubscriptionEvent(subscriber_id=row.id, event_type="pending"))
    elif row.confirmation_sent_at is None:
        # Retry the same deterministic token, so a response lost after SMTP
        # acceptance does not invalidate the link already delivered.
        row.confirmation_delivery_due_at = _now()
    session.add(row)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise NewsletterError("Subscription could not be processed. Please try again.", 409) from None
    return row.id


def _send_one(session: Session, settings: Settings, row: NewsletterSubscriber) -> bool:
    email = row.email
    subscriber_id = row.id
    confirm = _token(settings, "confirm", row.id, row.confirmation_nonce)
    unsubscribe = _token(settings, "unsubscribe", row.id, row.unsubscribe_nonce)
    base = str(settings.storefront_base_url).rstrip("/")
    confirm_url = f"{base}/newsletter/confirm?token={confirm}"
    unsubscribe_url = f"{base}/newsletter/unsubscribe?token={unsubscribe}"
    lease = _now() + DELIVERY_LEASE
    row.confirmation_delivery_due_at = lease
    session.add(row)
    session.commit()
    try:
        send_newsletter_confirmation(settings, email, confirm_url, unsubscribe_url)
    except MailDeliveryError:
        current = session.exec(select(NewsletterSubscriber).where(NewsletterSubscriber.id == subscriber_id)
                               .with_for_update()).one_or_none()
        if current and _utc(current.confirmation_delivery_due_at) == lease:
            current.delivery_attempts += 1
            if current.delivery_attempts >= MAX_DELIVERY_ATTEMPTS:
                current.confirmation_delivery_due_at = None
            else:
                current.confirmation_delivery_due_at = _now() + DELIVERY_BACKOFF * (2 ** (current.delivery_attempts - 1))
            session.add(current)
            session.commit()
        logger.warning("Newsletter confirmation email delivery failed.")
        return False
    current = session.exec(select(NewsletterSubscriber).where(NewsletterSubscriber.id == subscriber_id)
                           .with_for_update()).one_or_none()
    if current and _utc(current.confirmation_delivery_due_at) == lease:
        current.confirmation_delivery_due_at = None
        current.confirmation_sent_at = _now()
        current.updated_at = _now()
        session.add(current)
        session.commit()
    return True


def send_pending_confirmations(session: Session, settings: Settings, limit: int,
                               subscriber_id: int | None = None) -> tuple[int, int]:
    if not settings.newsletter_configured:
        raise NewsletterError("Newsletter email delivery is not configured.", 503)
    sent = failed = 0
    for _ in range(limit):
        query = select(NewsletterSubscriber).where(
            NewsletterSubscriber.status == "pending",
            col(NewsletterSubscriber.confirmation_delivery_due_at) <= _now(),
            col(NewsletterSubscriber.confirmation_token_hash).is_not(None),
        )
        if subscriber_id is not None:
            query = query.where(NewsletterSubscriber.id == subscriber_id)
        row = session.exec(query.order_by(col(NewsletterSubscriber.confirmation_delivery_due_at))
                           .limit(1).with_for_update(skip_locked=True)).one_or_none()
        if row is None:
            break
        if row.confirmation_expires_at is None or row.confirmation_expires_at.replace(
                tzinfo=row.confirmation_expires_at.tzinfo or UTC) <= _now():
            row.confirmation_delivery_due_at = None
            session.add(row)
            session.commit()
            continue
        if _send_one(session, settings, row):
            sent += 1
        else:
            failed += 1
    return sent, failed


def confirm(session: Session, token: str) -> str:
    if not token or len(token) > 128:
        return "invalid"
    row = session.exec(select(NewsletterSubscriber).where(
        NewsletterSubscriber.confirmation_token_hash == _token_hash(token)).with_for_update()).one_or_none()
    if row is None:
        return "invalid"
    if row.status == "subscribed":
        return "already_confirmed"
    if row.status != "pending":
        return "invalid"
    if row.confirmation_expires_at is None or row.confirmation_expires_at.replace(
            tzinfo=row.confirmation_expires_at.tzinfo or UTC) <= _now():
        return "expired"
    row.status = "subscribed"
    row.confirmed_at = _now()
    row.confirmation_delivery_due_at = None
    row.updated_at = _now()
    session.add(row)
    session.add(NewsletterSubscriptionEvent(subscriber_id=row.id, event_type="subscribed"))
    session.commit()
    return "subscribed"


def unsubscribe(session: Session, token: str) -> str:
    if not token or len(token) > 128:
        return "invalid"
    row = session.exec(select(NewsletterSubscriber).where(
        NewsletterSubscriber.unsubscribe_token_hash == _token_hash(token)).with_for_update()).one_or_none()
    if row is None:
        return "invalid"
    if row.status == "unsubscribed":
        return "invalid"
    row.status = "unsubscribed"
    row.unsubscribed_at = _now()
    row.confirmation_token_hash = None
    row.confirmation_nonce = None
    row.confirmation_expires_at = None
    row.confirmation_delivery_due_at = None
    row.updated_at = _now()
    session.add(row)
    session.add(NewsletterSubscriptionEvent(subscriber_id=row.id, event_type="unsubscribed"))
    session.commit()
    return "unsubscribed"


def list_subscribers(session: Session, *, search: str | None, status: str | None,
                     page: int, per_page: int) -> NewsletterSubscriberPage:
    conditions = []
    if status:
        conditions.append(NewsletterSubscriber.status == status)
    if search and search.strip():
        conditions.append(col(NewsletterSubscriber.email).icontains(search.strip(), autoescape=True))
    total = session.exec(select(func.count(NewsletterSubscriber.id)).where(*conditions)).one()
    rows = session.exec(select(NewsletterSubscriber).where(*conditions)
        .order_by(col(NewsletterSubscriber.created_at).desc(), col(NewsletterSubscriber.id).desc())
        .offset((page - 1) * per_page).limit(per_page)).all()
    counts = dict(session.exec(select(NewsletterSubscriber.status, func.count(NewsletterSubscriber.id))
                               .group_by(NewsletterSubscriber.status)).all())
    return NewsletterSubscriberPage(
        items=[NewsletterSubscriberRead.model_validate(row, from_attributes=True) for row in rows],
        total=total, page=page, per_page=per_page,
        stats=NewsletterStats(total=sum(counts.values()), subscribed=counts.get("subscribed", 0),
            pending=counts.get("pending", 0), unsubscribed=counts.get("unsubscribed", 0)),
    )


def get_subscriber(session: Session, subscriber_id: int) -> NewsletterSubscriberDetail | None:
    row = session.get(NewsletterSubscriber, subscriber_id)
    if row is None:
        return None
    events = session.exec(select(NewsletterSubscriptionEvent).where(
        NewsletterSubscriptionEvent.subscriber_id == subscriber_id)
        .order_by(col(NewsletterSubscriptionEvent.created_at), col(NewsletterSubscriptionEvent.id))).all()
    return NewsletterSubscriberDetail(
        **NewsletterSubscriberRead.model_validate(row, from_attributes=True).model_dump(),
        history=[NewsletterEventRead(event_type=item.event_type, created_at=item.created_at) for item in events],
    )


def subscribed_csv(session: Session) -> str:
    emails = session.exec(select(NewsletterSubscriber.email).where(
        NewsletterSubscriber.status == "subscribed").order_by(col(NewsletterSubscriber.email))).all()
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(["email"])
    for email in emails:
        safe = f"'{email}" if email[:1] in {"=", "+", "-", "@"} else email
        writer.writerow([safe])
    return output.getvalue()
