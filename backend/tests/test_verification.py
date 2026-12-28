"""Service-level tests for app.core.verification.

The API integration for email verification does not exist yet, so these tests
drive the service functions directly inside an application context, the same
way the API views will.
"""

import re
import threading
import time
from datetime import UTC, datetime, timedelta

import pytest
from pydantic import SecretStr
from sqlmodel import Session, select
from werkzeug.security import check_password_hash

from app.core import recovery, verification
from app.core.auth import hash_password
from app.core.mail import MailDeliveryError
from app.models.identity import AccessSession, Account, EmailVerification

PLACEHOLDER = "a placeholder password for the store"
NEW_PASSWORD = "a verified owner password here"
SOURCE = "127.0.0.1"


@pytest.fixture
def verification_box(client, monkeypatch):
    settings = client.application.extensions["meadi_settings"]
    monkeypatch.setattr(settings, "smtp_host", "mail.example.org")
    monkeypatch.setattr(settings, "smtp_from_email", "noreply@example.org")
    monkeypatch.setattr(settings, "reset_code_secret", SecretStr("test-only-mail-secret-" * 3))
    messages = []

    def capture(settings, address, code):
        messages.append((address, code))

    monkeypatch.setattr(verification, "send_verification_code", capture)
    return messages


@pytest.fixture
def make_account(client, engine):
    def create(email, *, verified=False, active=True, password=PLACEHOLDER):
        with Session(engine) as db:
            account = Account(
                email=email,
                password_hash=hash_password(password),
                role="customer",
                is_active=active,
                email_verified=verified,
            )
            db.add(account)
            db.commit()
            db.refresh(account)
            return account.id
    return create


def request(client, email, source=SOURCE):
    with client.application.app_context():
        verification.request_email_verification(email, source)


def deliver(client):
    with client.application.app_context():
        return verification.send_pending_verifications(limit=50)


def confirm(client, email, code, source=SOURCE, new_password=NEW_PASSWORD):
    with client.application.app_context():
        return verification.confirm_email_verification(email, code, new_password, source)


def make_due(engine, email):
    with Session(engine) as db:
        account = db.exec(select(Account).where(Account.email == email)).one()
        reset = db.get(EmailVerification, account.id)
        reset.next_delivery_at = datetime.now(UTC) - timedelta(seconds=1)
        db.commit()


def active_code(engine, settings, email):
    """Insert a live verification row for an account, bypassing the queue."""
    with Session(engine) as db:
        account = db.exec(select(Account).where(Account.email == email)).one()
        code = "12345678"
        db.add(EmailVerification(
            account_id=account.id, requested_at=datetime.now(UTC), next_delivery_at=None,
            delivery_attempts=0,
            code_digest=verification._code_digest(settings, code),
            expires_at=datetime.now(UTC) + timedelta(minutes=10), failed_attempts=0,
        ))
        db.commit()
        return code


def test_code_generation_is_purpose_separated_from_recovery(client, engine, verification_box, make_account):
    make_account("reader@example.org")
    request(client, "reader@example.org")
    assert deliver(client) == (1, 0)
    (recipient, code), = verification_box
    assert recipient == "reader@example.org"
    assert re.fullmatch(r"\d{8}", code)
    settings = client.application.extensions["meadi_settings"]
    with Session(engine) as db:
        account = db.exec(select(Account)).one()
        reset = db.exec(select(EmailVerification)).one()
        assert verification._code_digest(settings, code) == reset.code_digest
        assert verification._code_digest(settings, code) != recovery._code_digest(settings, code)
        assert code != recovery._pending_code(settings, account.id, reset.requested_at)


def test_request_and_delivery_for_an_unverified_customer(client, engine, verification_box, make_account):
    make_account("reader@example.org")
    request(client, "reader@example.org")
    with Session(engine) as db:
        reset = db.exec(select(EmailVerification)).one()
        assert reset.next_delivery_at is not None and reset.code_digest is None
    assert deliver(client) == (1, 0)
    (recipient, code), = verification_box
    assert recipient == "reader@example.org"
    with Session(engine) as db:
        reset = db.exec(select(EmailVerification)).one()
        assert reset.code_digest == verification._code_digest(
            client.application.extensions["meadi_settings"], code
        )
        assert reset.next_delivery_at is None and reset.expires_at is not None


def test_request_skips_unknown_inactive_and_verified_accounts(client, engine, verification_box, make_account):
    make_account("disabled@example.org", active=False)
    make_account("verified@example.org", verified=True)
    request(client, "unknown@example.org")
    request(client, "disabled@example.org")
    request(client, "verified@example.org")
    assert deliver(client) == (0, 0)
    assert not verification_box
    with Session(engine) as db:
        assert db.exec(select(EmailVerification)).all() == []


def test_duplicate_requests_coalesce_into_one_delivery(client, engine, verification_box, make_account):
    make_account("reader@example.org")
    request(client, "reader@example.org")
    request(client, "reader@example.org")
    assert deliver(client) == (1, 0)
    assert deliver(client) == (0, 0)
    assert [address for address, _ in verification_box] == ["reader@example.org"]


def test_request_source_quota_limits_queueing(client, engine, verification_box, make_account):
    make_account("customer@example.org")
    for index in range(10):
        request(client, f"missing{index}@example.org")
    request(client, "customer@example.org")
    assert deliver(client) == (0, 0)
    assert not verification_box
    request(client, "customer@example.org", source="192.0.2.7")
    assert deliver(client) == (1, 0)
    assert [address for address, _ in verification_box] == ["customer@example.org"]


def test_failed_delivery_never_activates_a_code_and_retries(
    client, engine, verification_box, make_account, monkeypatch,
):
    make_account("recipient@example.org")
    request(client, "recipient@example.org")
    attempted = []

    def fail_send(settings, address, code):
        attempted.append(code)
        raise MailDeliveryError("SMTP delivery failed.")

    with monkeypatch.context() as patch:
        patch.setattr(verification, "send_verification_code", fail_send)
        assert deliver(client) == (0, 1)
    assert confirm(client, "recipient@example.org", attempted[0]) is False
    assert deliver(client) == (0, 0)  # Backoff defers the retry.
    make_due(engine, "recipient@example.org")
    assert deliver(client) == (1, 0)
    (recipient, code), = verification_box
    assert recipient == "recipient@example.org" and code == attempted[0]
    assert confirm(client, "recipient@example.org", code) is True


def test_retry_after_a_crash_resends_the_same_code(
    client, engine, verification_box, make_account, monkeypatch,
):
    make_account("reader@example.org")
    request(client, "reader@example.org")
    sent = []

    def crash_after_accept(settings, address, code):
        # SMTP accepted the message; the worker dies before the finalize commit.
        sent.append((address, code))
        raise RuntimeError("worker crash after SMTP acceptance")

    with monkeypatch.context() as patch:
        patch.setattr(verification, "send_verification_code", crash_after_accept)
        with pytest.raises(RuntimeError):
            deliver(client)
    first_code = sent[0][1]
    # The accepted code is not confirmable until a successful attempt records it.
    assert confirm(client, "reader@example.org", first_code) is False
    assert deliver(client) == (0, 0)  # The lease defers other workers.
    make_due(engine, "reader@example.org")
    assert deliver(client) == (1, 0)
    (recipient, retried_code), = verification_box
    assert recipient == "reader@example.org" and retried_code == first_code
    assert confirm(client, "reader@example.org", first_code) is True


def test_concurrent_workers_never_deliver_the_same_request(
    client, engine, verification_box, make_account, monkeypatch,
):
    if engine.dialect.name != "postgresql":
        pytest.skip("requires --postgres")
    emails = [f"reader-{index}@example.org" for index in range(8)]
    for email in emails:
        make_account(email)
        request(client, email)
    sent = []

    def slow_capture(settings, address, code):
        sent.append((address, code))
        time.sleep(0.1)  # Widen the window between lease and finalize.

    monkeypatch.setattr(verification, "send_verification_code", slow_capture)
    errors = []
    results = {}

    def worker(name):
        try:
            with client.application.app_context():
                results[name] = verification.send_pending_verifications(limit=50)
        except BaseException as error:  # surfaced after join
            errors.append(error)

    threads = [threading.Thread(target=worker, args=(name,)) for name in ("one", "two")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert not errors
    assert sum(delivered for delivered, _ in results.values()) == 8
    addresses = [address for address, _ in sent]
    assert len(addresses) == 8 and len(set(addresses)) == 8
    with Session(engine) as db:
        rows = db.exec(select(EmailVerification)).all()
        assert len(rows) == 8
        assert all(row.next_delivery_at is None and row.code_digest for row in rows)


def test_stale_worker_cannot_overwrite_a_newer_delivery(
    client, engine, verification_box, make_account, monkeypatch,
):
    if engine.dialect.name != "postgresql":
        pytest.skip("requires --postgres")
    make_account("contested@example.org")
    request(client, "contested@example.org")
    delivered = []
    calls = []
    stale_sending = threading.Event()
    newer_finished = threading.Event()
    errors = []

    def contested_send(settings, address, code):
        calls.append((address, code))
        if len(calls) == 1:
            # The first worker's SMTP call outlives its lease.
            stale_sending.set()
            newer_finished.wait(timeout=10)
            raise MailDeliveryError("stale attempt failed after its lease expired")
        delivered.append((address, code))

    monkeypatch.setattr(verification, "send_verification_code", contested_send)
    results = {}

    def worker(name):
        try:
            with client.application.app_context():
                results[name] = verification.send_pending_verifications(limit=50)
        except BaseException as error:  # surfaced after join
            errors.append(error)

    stale = threading.Thread(target=worker, args=("stale",))
    stale.start()
    assert stale_sending.wait(timeout=10)
    # The lease expires while the stale worker is still sending.
    make_due(engine, "contested@example.org")
    newer = threading.Thread(target=worker, args=("newer",))
    newer.start()
    newer.join(timeout=30)
    stale.join(timeout=30)
    assert not errors and not stale.is_alive() and not newer.is_alive()
    assert results["newer"] == (1, 0)
    assert results["stale"] == (0, 0)  # Voided by the lease check: nothing recorded.
    (recipient, code), = delivered
    assert recipient == "contested@example.org"
    with Session(engine) as db:
        reset = db.exec(select(EmailVerification)).one()
        assert reset.next_delivery_at is None and reset.code_digest
        assert reset.expires_at is not None and reset.delivery_attempts == 0
    assert confirm(client, "contested@example.org", code) is True


def test_confirmation_transfers_the_account_to_the_verifier(client, engine, verification_box, make_account):
    make_account("reader@example.org")
    request(client, "reader@example.org")
    deliver(client)
    (_, code), = verification_box
    assert confirm(client, "reader@example.org", code) is True
    with Session(engine) as db:
        account = db.exec(select(Account)).one()
        assert account.email_verified is True
        assert account.role == "customer"
        assert check_password_hash(account.password_hash, NEW_PASSWORD)
        assert not check_password_hash(account.password_hash, PLACEHOLDER)
        assert db.exec(select(EmailVerification)).all() == []


def test_confirm_rejects_wrong_expired_and_used_codes(client, engine, verification_box, make_account):
    make_account("editor@example.org")
    request(client, "editor@example.org")
    deliver(client)
    (_, code), = verification_box
    wrong = str((int(code) + 1) % 100_000_000).zfill(8)
    assert confirm(client, "editor@example.org", wrong) is False
    assert confirm(client, "unknown@example.org", code) is False
    with Session(engine) as db:
        reset = db.exec(select(EmailVerification)).one()
        assert reset.failed_attempts == 1
        reset.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        db.commit()
    assert confirm(client, "editor@example.org", code) is False
    with Session(engine) as db:
        reset = db.exec(select(EmailVerification)).one()
        reset.expires_at = datetime.now(UTC) + timedelta(minutes=10)
        reset.failed_attempts = 0
        db.commit()
    assert confirm(client, "editor@example.org", code) is True
    assert confirm(client, "editor@example.org", code) is False  # Already used.


def test_confirm_attempt_limit_blocks_the_correct_code(client, engine, verification_box, make_account):
    make_account("editor@example.org")
    request(client, "editor@example.org")
    deliver(client)
    (_, code), = verification_box
    wrong = str((int(code) + 1) % 100_000_000).zfill(8)
    for _ in range(5):
        assert confirm(client, "editor@example.org", wrong) is False
    assert confirm(client, "editor@example.org", code) is False
    with Session(engine) as db:
        account = db.exec(select(Account)).one()
        assert account.email_verified is False


def test_confirm_source_quota(client, engine, verification_box, make_account):
    make_account("customer@example.org")
    request(client, "customer@example.org")
    deliver(client)
    (_, code), = verification_box
    for index in range(30):
        assert confirm(client, f"missing{index}@example.org", code) is False
    assert confirm(client, "customer@example.org", code) is False
    assert confirm(client, "customer@example.org", code, source="192.0.2.7") is True


def test_confirm_rejects_verified_and_inactive_accounts(client, engine, verification_box, make_account):
    settings = client.application.extensions["meadi_settings"]
    make_account("verified@example.org", verified=True)
    make_account("disabled@example.org", active=False)
    for email in ("verified@example.org", "disabled@example.org"):
        code = active_code(engine, settings, email)
        assert confirm(client, email, code) is False
    with Session(engine) as db:
        verified = db.exec(select(Account).where(Account.email == "verified@example.org")).one()
        assert verified.email_verified is True


def test_successful_confirmation_revokes_sessions_and_clears_lockout(
    client, engine, verification_box, make_account,
):
    make_account("reader@example.org")
    request(client, "reader@example.org")
    deliver(client)
    (_, code), = verification_box
    with Session(engine) as db:
        account = db.exec(select(Account)).one()
        account.failed_attempts = 4
        account.locked_until = datetime.now(UTC) + timedelta(hours=1)
        db.add(AccessSession(
            token_digest="a" * 64, account_id=account.id,
            expires_at=datetime.now(UTC) + timedelta(hours=1),
        ))
        db.commit()
    assert confirm(client, "reader@example.org", code) is True
    with Session(engine) as db:
        account = db.exec(select(Account)).one()
        assert account.email_verified is True
        assert account.failed_attempts == 0 and account.locked_until is None
        assert db.exec(select(AccessSession)).all() == []
