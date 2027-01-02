"""Password recovery: queued email delivery, source quotas, and one-time codes."""

import hashlib
import hmac
from datetime import UTC, datetime, timedelta

from flask import current_app
from sqlalchemy import delete
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, col, select

from app.core.auth import MAX_PASSWORD_LENGTH, MIN_CUSTOMER_PASSWORD_LENGTH, MIN_PASSWORD_LENGTH, hash_password
from app.core.config import Settings
from app.core.database import get_session
from app.core.mail import MailDeliveryError, send_reset_code
from app.models.identity import AccessSession, Account, PasswordReset, ResetRateLimit


CODE_TTL = timedelta(minutes=10)
MAX_CONFIRM_ATTEMPTS = 5
REQUEST_QUOTA_LIMIT = 10
CONFIRM_QUOTA_LIMIT = 30
QUOTA_WINDOW = timedelta(hours=1)
MAX_DELIVERY_ATTEMPTS = 5
# SMTP operations in app/core/mail.py use 10-second timeouts (connect,
# starttls, login and send give a worst case of about 40 seconds), so this
# lease comfortably outlives the network call it protects. A worker that
# still misses it is voided by the lease check in _finalize_attempt().
DELIVERY_LEASE = timedelta(minutes=5)
DELIVERY_BACKOFF = timedelta(minutes=5)
STALE_CODE_GRACE = timedelta(hours=1)


def _code_digest(settings: Settings, code: str) -> str:
    """Key the code digest with RESET_CODE_SECRET so leaked digests cannot be brute-forced."""
    key = settings.reset_code_secret.get_secret_value().encode("utf-8")
    return hmac.new(key, code.encode("ascii"), hashlib.sha256).hexdigest()


def _pending_code(settings: Settings, account_id: int, requested_at: datetime) -> str:
    """Derive the 8-digit code promised by a queued request.

    The code is a keyed function of the request row, so every delivery attempt
    for one request sends the same code. A retry after a crash between SMTP
    acceptance and the database commit therefore resends the exact code the
    user already received instead of issuing a replacement that would strand
    the delivered email. No code is ever stored in the database.
    """
    stamp = _utc(requested_at).isoformat()
    payload = f"reset:{account_id}:{stamp}".encode("ascii")
    digest = hmac.new(
        settings.reset_code_secret.get_secret_value().encode("utf-8"), payload, hashlib.sha256
    ).digest()
    value = int.from_bytes(digest[:4], "big") % 10 ** 8
    return f"{value:08d}"


def _utc(value: datetime) -> datetime:
    # Some test engines return naive timestamps. All stored instants are UTC.
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value


def _locked_quota_row(session: Session, key: str) -> ResetRateLimit | None:
    return session.exec(
        select(ResetRateLimit).where(ResetRateLimit.key == key).with_for_update()
    ).one_or_none()


def _consume_quota(session: Session, key: str, limit: int) -> bool:
    """Count one attempt from a source against its fixed window; False when exhausted.

    The counter row is locked before it is read or changed, so simultaneous
    requests from one source serialize instead of each reading the same count.
    A brand-new key is inserted first and, on a unique conflict, retried under
    the lock against the winner's row.
    """
    now = datetime.now(UTC)
    row = _locked_quota_row(session, key)
    if row is None:
        row = ResetRateLimit(key=key, hits=0, expires_at=now + QUOTA_WINDOW)
        session.add(row)
        try:
            session.flush()
        except IntegrityError:
            # A concurrent request created the key first; count against its row.
            session.rollback()
            row = _locked_quota_row(session, key)
            if row is None:
                return False
    if _utc(row.expires_at) <= now:
        row.hits = 0
        row.expires_at = now + QUOTA_WINDOW
    allowed = row.hits < limit
    row.hits += 1
    session.commit()
    return allowed


def request_password_reset(email: str, remote_addr: str) -> None:
    """Queue a reset code for an active account, or silently do nothing.

    Unknown and disabled accounts share the same acknowledgement, and repeat
    requests coalesce into the pending or still-valid delivery. Every request
    counts against the source quota, so a source cannot reserve attempts by
    probing made-up addresses.
    """
    session = get_session()
    if not _consume_quota(session, f"request:{remote_addr}", REQUEST_QUOTA_LIMIT):
        return
    account = session.exec(
        select(Account).where(Account.email == email, col(Account.is_active).is_(True))
    ).one_or_none()
    if account is None:
        return
    now = datetime.now(UTC)
    pending = session.exec(
        select(PasswordReset)
        .where(col(PasswordReset.account_id) == account.id)
        .with_for_update()
    ).one_or_none()
    if pending is not None:
        if pending.next_delivery_at is not None:
            return  # A delivery is already queued for this account.
        if pending.expires_at is not None and _utc(pending.expires_at) > now:
            return  # The account still holds an unexpired code.
        # The previous code expired unused; reuse the row for a fresh request.
        pending.requested_at = now
        pending.next_delivery_at = now
        pending.delivery_attempts = 0
        pending.code_digest = None
        pending.expires_at = None
        pending.failed_attempts = 0
    else:
        session.add(PasswordReset(
            account_id=account.id, requested_at=now, next_delivery_at=now,
            delivery_attempts=0, code_digest=None, expires_at=None, failed_attempts=0,
        ))
    try:
        session.commit()
    except IntegrityError:
        # A concurrent request queued the same account first; coalesce with it.
        session.rollback()


def _finalize_attempt(
    session: Session, settings: Settings, account_id: int, code: str | None, lease_until: datetime,
) -> PasswordReset | None:
    """Re-lock a leased request and record the outcome of its SMTP attempt.

    Runs in a fresh transaction after the network call, so no database lock
    or transaction is ever held during SMTP. The outcome is applied only if
    the row still carries this worker's lease: a worker whose lease expired
    and was taken over by a newer claim rolls back without touching the row,
    so it can neither overwrite nor delete a newer result. A successful
    delivery activates the code; a failure only schedules a backoff and never
    activates anything.
    """
    reset = session.exec(
        select(PasswordReset)
        .where(col(PasswordReset.account_id) == account_id)
        .with_for_update()
    ).one_or_none()
    if reset is None:
        session.rollback()
        return None
    if reset.next_delivery_at is None or _utc(reset.next_delivery_at) != lease_until:
        # Another worker claimed the row after this lease expired.
        session.rollback()
        return None
    if code is None:
        reset.delivery_attempts += 1
        if reset.delivery_attempts >= MAX_DELIVERY_ATTEMPTS:
            session.delete(reset)
        else:
            backoff = DELIVERY_BACKOFF * (2 ** (reset.delivery_attempts - 1))
            reset.next_delivery_at = datetime.now(UTC) + backoff
    else:
        reset.code_digest = _code_digest(settings, code)
        reset.expires_at = datetime.now(UTC) + CODE_TTL
        reset.next_delivery_at = None
    session.commit()
    return reset


def send_pending_resets(limit: int) -> tuple[int, int]:
    """Deliver a bounded batch of queued reset codes; return (delivered, failed).

    Each request is claimed by leasing its row (FOR UPDATE SKIP LOCKED, the
    lease committed immediately), so no two workers can send for the same
    request and no lock or transaction spans the SMTP call. An outcome is
    recorded only while the row still carries the claiming worker's lease,
    so an expired lease voids that worker instead of overwriting a newer
    claim. The code for a request is deterministic, so a retry after a crash
    between SMTP acceptance and the finalize commit resends the same code
    instead of invalidating the email already delivered. A code becomes
    confirmable only when its delivery attempt commits.
    """
    settings: Settings = current_app.extensions["meadi_settings"]
    session = get_session()
    now = datetime.now(UTC)
    # Opportunistic cleanup keeps the quota and queue tables bounded.
    session.execute(delete(ResetRateLimit).where(col(ResetRateLimit.expires_at) <= now))
    session.execute(delete(PasswordReset).where(
        col(PasswordReset.next_delivery_at).is_(None),
        col(PasswordReset.expires_at) <= now - STALE_CODE_GRACE,
    ))
    session.commit()
    delivered = 0
    failed = 0
    for _ in range(limit):
        reset = session.exec(
            select(PasswordReset)
            .where(col(PasswordReset.next_delivery_at) <= now)
            .order_by(col(PasswordReset.next_delivery_at))
            .limit(1)
            .with_for_update(skip_locked=True)
        ).one_or_none()
        if reset is None:
            break
        account = session.get(Account, reset.account_id)
        if account is None or not account.is_active or account.email is None:
            session.delete(reset)
            session.commit()
            continue
        account_id = reset.account_id
        email = account.email
        code = _pending_code(settings, account_id, reset.requested_at)
        # Lease the row and release the lock and transaction before the
        # network call; other workers skip leased rows until it expires.
        lease_until = datetime.now(UTC) + DELIVERY_LEASE
        reset.next_delivery_at = lease_until
        session.commit()
        try:
            send_reset_code(settings, email, code)
        except MailDeliveryError:
            # A stale worker whose lease was taken over records nothing.
            if _finalize_attempt(session, settings, account_id, None, lease_until) is not None:
                failed += 1
            continue
        if _finalize_attempt(session, settings, account_id, code, lease_until) is not None:
            delivered += 1
    return delivered, failed


def confirm_password_reset(email: str, code: str, new_password: str, remote_addr: str) -> bool:
    """Verify an emailed code, replace the password, and end every session.

    Returns False for every failure shape — unknown account, no or expired
    code, exhausted attempts, or an exhausted source quota — so responses stay
    identical and reveal nothing about accounts. The reset row is locked while
    it is checked and consumed, so concurrent confirms serialize instead of
    undercounting failed attempts or replaying one code.
    """
    session = get_session()
    if not _consume_quota(session, f"confirm:{remote_addr}", CONFIRM_QUOTA_LIMIT):
        return False
    account = session.exec(
        select(Account).where(Account.email == email, col(Account.is_active).is_(True))
    ).one_or_none()
    if account is None:
        return False
    reset = session.exec(
        select(PasswordReset)
        .where(col(PasswordReset.account_id) == account.id)
        .with_for_update()
    ).one_or_none()
    if reset is None or reset.code_digest is None:
        return False
    now = datetime.now(UTC)
    if reset.expires_at is None or _utc(reset.expires_at) <= now:
        return False
    if reset.failed_attempts >= MAX_CONFIRM_ATTEMPTS:
        return False
    settings: Settings = current_app.extensions["meadi_settings"]
    if not hmac.compare_digest(reset.code_digest, _code_digest(settings, code)):
        reset.failed_attempts += 1
        session.commit()
        return False
    # Recovery serves both roles. The shared request accepts customer lengths,
    # but only a valid code can reach this role-specific policy check.
    minimum = MIN_PASSWORD_LENGTH if account.role == "admin" else MIN_CUSTOMER_PASSWORD_LENGTH
    if not minimum <= len(new_password) <= MAX_PASSWORD_LENGTH:
        return False
    account.password_hash = hash_password(new_password)
    account.failed_attempts = 0
    account.locked_until = None
    session.execute(delete(AccessSession).where(col(AccessSession.account_id) == account.id))
    session.delete(reset)
    session.commit()
    return True
