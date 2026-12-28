"""Crash-safe delivery behavior for the password recovery worker."""

import threading
import time
from datetime import UTC, datetime, timedelta

import pytest
from pydantic import SecretStr
from sqlmodel import Session, select

from app.core import recovery
from app.core.mail import MailDeliveryError
from app.models.identity import Account, PasswordReset

REQUEST = "/api/auth/password-reset/request"
CONFIRM = "/api/auth/password-reset/confirm"
NEW_PASSWORD = "a different password for the bookstore"


@pytest.fixture
def mailbox(client, monkeypatch):
    settings = client.application.extensions["meadi_settings"]
    monkeypatch.setattr(settings, "smtp_host", "mail.example.org")
    monkeypatch.setattr(settings, "smtp_from_email", "noreply@example.org")
    monkeypatch.setattr(settings, "reset_code_secret", SecretStr("test-only-mail-secret-" * 3))
    messages = []

    def capture(settings, address, code):
        messages.append((address, code))

    monkeypatch.setattr(recovery, "send_reset_code", capture)
    return messages


def deliver(client):
    result = client.application.test_cli_runner().invoke(args=["send-pending-resets"])
    assert result.exit_code == 0, result.output
    return result.output


def confirm(client, email, code):
    return client.post(CONFIRM, json={"email": email, "code": code, "new_password": NEW_PASSWORD})


def make_due(engine, email):
    with Session(engine) as db:
        account = db.exec(select(Account).where(Account.email == email)).one()
        reset = db.get(PasswordReset, account.id)
        reset.next_delivery_at = datetime.now(UTC) - timedelta(seconds=1)
        db.commit()


def test_retries_after_a_crash_resend_the_same_code(client, engine, provision_user, mailbox, monkeypatch):
    """An email accepted but never recorded is made valid by retries, not stranded."""
    email = "reader@example.org"
    provision_user(client, email)
    assert client.post(REQUEST, json={"email": email}).status_code == 202
    sent = []

    def crash_after_accept(settings, address, code):
        # SMTP accepted the message; the worker dies before the finalize commit.
        sent.append((address, code))
        raise RuntimeError("worker crash after SMTP acceptance")

    for _ in range(2):
        make_due(engine, email)
        with monkeypatch.context() as patch:
            patch.setattr(recovery, "send_reset_code", crash_after_accept)
            result = client.application.test_cli_runner().invoke(args=["send-pending-resets"])
            assert result.exit_code != 0 and isinstance(result.exception, RuntimeError)
    assert len(sent) == 2 and sent[0] == sent[1]
    first_code = sent[0][1]
    assert sent[0][0] == email
    # The accepted code is not confirmable until a successful attempt records it.
    assert confirm(client, email, first_code).status_code == 400
    # The lease defers other workers until it expires.
    deliver(client)
    assert not mailbox
    # Once due again, the retry resends the same code and activates it.
    make_due(engine, email)
    deliver(client)
    (recipient, retried_code), = mailbox
    assert recipient == email and retried_code == first_code
    assert confirm(client, email, first_code).status_code == 204


def test_stale_worker_cannot_overwrite_a_newer_delivery(
    client, engine, provision_user, mailbox, monkeypatch,
):
    """A worker whose lease expired is voided instead of undoing a newer claim."""
    if engine.dialect.name != "postgresql":
        pytest.skip("requires --postgres")
    email = "contested@example.org"
    provision_user(client, email)
    assert client.post(REQUEST, json={"email": email}).status_code == 202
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

    monkeypatch.setattr(recovery, "send_reset_code", contested_send)
    results = {}

    def run_worker(name):
        try:
            results[name] = client.application.test_cli_runner().invoke(args=["send-pending-resets"])
        except BaseException as error:  # surfaced after join
            errors.append(error)

    stale = threading.Thread(target=run_worker, args=("stale",))
    stale.start()
    assert stale_sending.wait(timeout=10)
    # The lease expires while the stale worker is still sending.
    make_due(engine, email)
    newer = threading.Thread(target=run_worker, args=("newer",))
    newer.start()
    newer.join(timeout=30)
    stale.join(timeout=30)
    assert not errors and not stale.is_alive() and not newer.is_alive()
    assert results["newer"].exit_code == 0, results["newer"].output
    # The stale failure was voided by the lease check: nothing to report.
    assert results["stale"].exit_code == 0, results["stale"].output
    (recipient, code), = delivered
    assert recipient == email
    with Session(engine) as db:
        reset = db.exec(select(PasswordReset)).one()
        assert reset.next_delivery_at is None and reset.code_digest
        assert reset.expires_at is not None and reset.delivery_attempts == 0
    assert confirm(client, email, code).status_code == 204


def test_concurrent_workers_never_deliver_the_same_request(
    client, engine, provision_user, mailbox, monkeypatch,
):
    if engine.dialect.name != "postgresql":
        pytest.skip("requires --postgres")
    emails = [f"reader-{index}@example.org" for index in range(8)]
    for email in emails:
        provision_user(client, email)
        assert client.post(REQUEST, json={"email": email}).status_code == 202
    sent = []

    def slow_capture(settings, address, code):
        sent.append((address, code))
        time.sleep(0.1)  # Widen the window between lease and finalize.

    monkeypatch.setattr(recovery, "send_reset_code", slow_capture)
    failures = []

    def worker():
        try:
            result = client.application.test_cli_runner().invoke(args=["send-pending-resets"])
            assert result.exit_code == 0, result.output
        except BaseException as error:  # surfaced after join
            failures.append(error)

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert failures == []
    addresses = [address for address, _ in sent]
    assert len(addresses) == 8 and len(set(addresses)) == 8
    with Session(engine) as db:
        rows = db.exec(select(PasswordReset)).all()
        assert len(rows) == 8
        assert all(row.next_delivery_at is None and row.code_digest for row in rows)
        assert all(row.expires_at is not None for row in rows)
