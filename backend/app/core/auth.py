"""Password login and bearer authentication for the shared API."""

import base64
import hashlib
import hmac
import re
import secrets
from datetime import UTC, datetime, timedelta
from functools import cache
from typing import Annotated, Literal, NamedTuple

import click
from apiflask import HTTPTokenAuth, abort
from email_validator import EmailNotValidError, validate_email
from flask import request
from flask.cli import with_appcontext
from pydantic import AfterValidator, Field, SecretStr
from sqlalchemy import delete, or_, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlmodel import col, select
from werkzeug.datastructures import Authorization
from werkzeug.security import check_password_hash, generate_password_hash

from app.core.config import Settings
from app.core.database import get_session
from app.models.identity import AccessSession, Account
from app.models.customer import Customer


SESSION_LIFETIME = timedelta(hours=1)
LOCK_DURATION = timedelta(minutes=15)
MAX_FAILURES = 5
PASSWORD_METHOD = "scrypt:32768:8:3"
MIN_PASSWORD_LENGTH = 15
MIN_CUSTOMER_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 128
SESSION_COOKIE_NAME = "meadi_session"
CSRF_COOKIE_NAME = "meadi_csrf"
CSRF_PURPOSE = b"meadi-store:csrf-v1"
CSRF_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


class CookieTokenAuth(HTTPTokenAuth):
    """HTTPTokenAuth that reads the session token from an HttpOnly cookie.

    The cookie carries the same opaque session token that the
    Authorization: Bearer header carried before; the header remains accepted
    for backward compatibility. When both are present, the cookie wins. All
    verification, role checks and revocation stay shared through the base
    class.
    """

    def get_auth(self):
        token = request.cookies.get(SESSION_COOKIE_NAME)
        if token:
            auth = Authorization(self.scheme)
            auth.token = token
            # Records the authentication source so authenticate() can apply
            # CSRF validation only to cookie-authenticated requests.
            auth.source = "cookie"
            return auth
        return super().get_auth()

    def authenticate(self, auth, stored_password=None):
        user = super().authenticate(auth, stored_password)
        if not user:
            return user
        # Cookie-authenticated state-changing requests must prove they are
        # same-origin: both the meadi_csrf cookie and the X-CSRF-Token header
        # must be the session-bound derivation of this session token. The
        # deterministic construction makes any two valid values identical,
        # and verify_csrf_token() compares them in constant time. Bearer-only
        # requests (no session cookie) keep their backward-compatible path.
        if getattr(auth, "source", None) == "cookie" and request.method in CSRF_METHODS:
            session_token = getattr(auth, "token", None)
            csrf_cookie = request.cookies.get(CSRF_COOKIE_NAME, "")
            csrf_header = request.headers.get("X-CSRF-Token", "")
            if not (verify_csrf_token(session_token, csrf_cookie)
                    and verify_csrf_token(session_token, csrf_header)):
                abort(403, "A valid CSRF token is required.")
        return user


bearer_auth = CookieTokenAuth(description="A session token issued by POST /api/auth/login.")


def normalized_email(value: str) -> str:
    """All account entry points use the same case-insensitive mailbox identity."""
    try:
        address = validate_email(value.strip(), check_deliverability=False).normalized.lower()
    except EmailNotValidError:
        raise ValueError("Enter a valid email address.") from None
    if len(address) > 254:
        raise ValueError("Email address exceeds 254 characters.")
    return address


AccountEmail = Annotated[str, AfterValidator(normalized_email), Field(json_schema_extra={"format": "email"})]
NewPassword = Annotated[SecretStr, Field(min_length=MIN_PASSWORD_LENGTH, max_length=MAX_PASSWORD_LENGTH)]
CustomerPassword = Annotated[SecretStr, Field(min_length=MIN_CUSTOMER_PASSWORD_LENGTH, max_length=MAX_PASSWORD_LENGTH)]


def hash_password(password: str) -> str:
    return generate_password_hash(password, method=PASSWORD_METHOD)


class Principal(NamedTuple):
    account_id: int
    role: str
    token_digest: str


@cache
def _dummy_hash() -> str:
    # Unknown accounts go through the same password verifier as existing ones.
    return hash_password(secrets.token_urlsafe(32))


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def issue_csrf_token(session_token: str) -> str:
    """Derive a URL-safe CSRF token cryptographically bound to one session.

    The session token itself is the HMAC-SHA256 key, so the CSRF token is a
    keyed function of a fixed purpose separator. Nothing is stored anywhere:
    the same construction recomputes the expected value from the session
    token that arrives with the request (in the HttpOnly cookie or the
    backward-compatible bearer header). The session token is a 256-bit
    secret, so the derived value reveals nothing about it, and a CSRF token
    issued for one session can never be valid for another.
    """
    digest = hmac.new(session_token.encode("ascii"), CSRF_PURPOSE, hashlib.sha256).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def verify_csrf_token(session_token: str, presented_token: str) -> bool:
    """Reject any CSRF token that was not derived from this session token.

    Malformed input — missing, non-string, wrong length, or characters
    outside the URL-safe alphabet — is rejected before the constant-time
    comparison, and never raises.
    """
    if not isinstance(presented_token, str):
        return False
    if re.fullmatch(r"[A-Za-z0-9_-]{43}", presented_token) is None:
        return False
    expected = issue_csrf_token(session_token)
    return secrets.compare_digest(expected, presented_token)


def issue_token(email: str, password: str) -> str | None:
    session = get_session()
    # Serialize failure counters and lock expiry across Passenger workers.
    account = session.exec(select(Account).where(Account.email == email).with_for_update()).one_or_none()
    verified = check_password_hash(account.password_hash if account else _dummy_hash(), password)
    if account is None or not account.is_active:
        return None
    now = datetime.now(UTC)
    if account.locked_until is not None:
        # Some test engines return naive timestamps. All stored instants are UTC.
        locked_until = account.locked_until
        if locked_until.tzinfo is None:
            locked_until = locked_until.replace(tzinfo=UTC)
        if locked_until > now:
            return None
        account.failed_attempts = 0
        account.locked_until = None
    if not verified:
        account.failed_attempts += 1
        if account.failed_attempts >= MAX_FAILURES:
            account.locked_until = now + LOCK_DURATION
        session.commit()
        return None

    if not account.email_verified:
        return None

    account.failed_attempts = 0
    account.locked_until = None
    if account.role == "customer":
        session.execute(update(Customer).where(Customer.account_id == account.id)
                        .values(last_login_at=now))
    session.execute(delete(AccessSession).where(
        col(AccessSession.account_id) == account.id, col(AccessSession.expires_at) <= now,
    ))
    token = secrets.token_urlsafe(32)
    session.add(AccessSession(token_digest=_digest(token), account_id=account.id, expires_at=now + SESSION_LIFETIME))
    session.commit()
    return token


@bearer_auth.verify_token
def verify_token(token: str) -> Principal | None:
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
        return None
    digest = _digest(token)
    row = get_session().exec(
        select(Account.id, Account.role)
        .join(AccessSession, col(AccessSession.account_id) == col(Account.id))
        .where(
            AccessSession.token_digest == digest,
            col(AccessSession.expires_at) > datetime.now(UTC),
            col(Account.is_active).is_(True),
            col(Account.email_verified).is_(True),
        )
    ).one_or_none()
    return Principal(row.id, row.role, digest) if row is not None else None


@bearer_auth.get_user_roles
def account_role(principal: Principal) -> str:
    return principal.role


def revoke_session(principal: Principal) -> None:
    session = get_session()
    session.execute(delete(AccessSession).where(col(AccessSession.token_digest) == principal.token_digest))
    session.commit()


def create_account(email: str, password: str, role: Literal["customer", "admin"],
                   *, first_name: str | None = None, last_name: str | None = None,
                   phone: str | None = None) -> bool:
    """Insert a new account, preserving existing credentials on an email conflict."""
    account = Account(email=email, password_hash=hash_password(password), role=role)
    session = get_session()
    session.add(account)
    try:
        session.flush()
        if role == "customer":
            session.add(Customer(account_id=account.id, first_name=first_name,
                                 last_name=last_name, phone=phone))
        session.commit()
    except IntegrityError:
        session.rollback()
        if session.exec(select(Account.id).where(Account.email == email)).first() is None:
            raise
        return False
    return True


def ensure_admin_account(settings: Settings) -> None:
    """Provision the single configured administrator on first startup.

    The credentials come from the private .env file; when they are unset,
    nothing happens. The administrator is created at most once: an existing
    matching administrator is preserved untouched — including a password
    changed later through password recovery — while a mismatching identity,
    a conflicting ordinary account, or more than one existing administrator
    stops startup with a clear error. Concurrent first boots are resolved by
    the unique constraints. Ordinary accounts are never promoted.
    """
    if settings.admin_username is None:
        return  # Settings enforces all-or-nothing administrator configuration.
    session = get_session()

    admins = session.exec(
        select(Account.email, Account.username, Account.is_active, Account.email_verified)
        .where(Account.role == "admin")
    ).all()
    if len(admins) > 1:
        raise ValueError("More than one administrator account already exists.")
    if admins:
        existing_email, existing_username, existing_active, existing_verified = admins[0]
        if existing_email != settings.admin_email or existing_username != settings.admin_username:
            raise ValueError(
                "The configured administrator does not match the existing administrator account."
            )
        if not existing_active or not existing_verified:
            raise ValueError(
                "The existing administrator account is not active and verified."
            )
        return  # Preserve the existing account and password on every restart.

    # Never promote or hijack an ordinary account with the configured identity.
    conflict = session.exec(
        select(Account).where(or_(
            Account.email == settings.admin_email,
            Account.username == settings.admin_username,
        ))
    ).first()
    if conflict is not None:
        raise ValueError(
            "The configured administrator email or username is already used by another account."
        )

    session.add(Account(
        username=settings.admin_username,
        email=settings.admin_email,
        password_hash=hash_password(settings.admin_password.get_secret_value()),
        role="admin",
        is_active=True,
        email_verified=True,
    ))
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        # A concurrent startup may have provisioned the administrator first;
        # accept only a single, matching, active and verified administrator.
        remaining = session.exec(
            select(Account.email, Account.username, Account.is_active, Account.email_verified)
            .where(Account.role == "admin")
        ).all()
        if len(remaining) > 1:
            raise ValueError("More than one administrator account already exists.") from None
        if not remaining:
            raise ValueError(
                "The configured administrator email or username is already used by another account."
            ) from None
        existing_email, existing_username, existing_active, existing_verified = remaining[0]
        if existing_email != settings.admin_email or existing_username != settings.admin_username:
            raise ValueError(
                "The configured administrator does not match the existing administrator account."
            ) from None
        if not existing_active or not existing_verified:
            raise ValueError(
                "The existing administrator account is not active and verified."
            ) from None


@click.command("create-user")
@click.argument("email", type=normalized_email)
@with_appcontext
def create_user_command(email: str) -> None:
    """Provision a customer account using a private operator terminal.

    Administrators are provisioned only by the automatic startup bootstrap,
    never through this command.
    """
    password = click.prompt("Password", hide_input=True, confirmation_prompt=True)
    if not MIN_CUSTOMER_PASSWORD_LENGTH <= len(password) <= MAX_PASSWORD_LENGTH:
        raise click.ClickException(f"Use a password between {MIN_CUSTOMER_PASSWORD_LENGTH} and {MAX_PASSWORD_LENGTH} characters.")
    try:
        if not create_account(email, password, role="customer"):
            raise click.ClickException("An account already uses that email.")
    except SQLAlchemyError:
        raise click.ClickException("Could not create the user. Check database access and migrations.") from None
    click.echo(f"Created customer account {email}.")


@click.command("set-user-email")
@click.argument("username")
@click.argument("email", type=normalized_email)
@with_appcontext
def set_user_email_command(username: str, email: str) -> None:
    """Associate a verified mailbox with a legacy username that has no email yet."""
    try:
        session = get_session()
        account_id = session.execute(
            update(Account)
            .where(Account.username == username.lower(), col(Account.email).is_(None))
            .values(email=email, email_verified=True)
            .returning(Account.id)
        ).scalar_one_or_none()
        if account_id is None:
            raise click.ClickException("No unlinked account has that username.")
        session.commit()
    except IntegrityError:
        session.rollback()
        raise click.ClickException("The email is already associated with another account.") from None
    except SQLAlchemyError:
        raise click.ClickException("Could not link the email. Check database access and migrations.") from None
    click.echo(f"Linked email to legacy account {username.lower()}.")
