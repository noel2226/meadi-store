from datetime import UTC, datetime, timedelta

from pydantic import SecretStr
import pytest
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


@pytest.mark.parametrize("role", ["customer", "admin"])
def test_reset_changes_password_and_revokes_all_old_sessions(client, provision_user, mailbox, caplog, role):
    email = "reader@example.org"
    password, first = provision_user(client, email, role)
    credentials = {"email": email, "password": password}
    second = client.post("/api/auth/login", json=credentials).json["access_token"]
    _, other_account_token = provision_user(client, "another@example.org")
    response = client.post(REQUEST, json={"email": email.upper()})
    assert response.status_code == 202 and response.cache_control.no_store
    assert not mailbox
    output = deliver(client)
    (recipient, code), = mailbox
    assert recipient == email
    assert code and code not in response.text + output + caplog.text

    assert confirm(client, "another@example.org", code).status_code == 400
    reset = confirm(client, email, code)
    assert reset.status_code == 204 and reset.cache_control.no_store
    assert confirm(client, email, code).status_code == 400
    assert client.post("/api/auth/login", json=credentials).status_code == 401
    # The browser still carries the now-revoked session cookie. Its precedence
    # over Authorization must not be mistaken for invalidating another user.
    assert client.get("/api/admin/books", headers={
        "Authorization": f"Bearer {other_account_token}"}).status_code == 401
    bearer_client = client.application.test_client(use_cookies=False)
    for token in (first, second):
        assert bearer_client.post("/api/auth/logout", headers={
            "Authorization": f"Bearer {token}"}).status_code == 401
    other_headers = {"Authorization": f"Bearer {other_account_token}"}
    assert bearer_client.get("/api/admin/books", headers=other_headers).status_code == 403
    assert bearer_client.post("/api/auth/logout", headers=other_headers).status_code == 204
    assert bearer_client.get("/api/admin/books", headers=other_headers).status_code == 401
    token = client.post("/api/auth/login", json={"email": email, "password": NEW_PASSWORD}).json["access_token"]
    assert client.get("/api/admin/books", headers={"Authorization": f"Bearer {token}"}).status_code == (
        200 if role == "admin" else 403
    )


def test_recovery_requests_hide_account_existence_and_coalesce_deliveries(client, provision_user, mailbox, engine):
    provision_user(client, "active@example.org")
    provision_user(client, "disabled@example.org")
    with Session(engine) as db:
        disabled = db.exec(select(Account).where(Account.email == "disabled@example.org")).one()
        disabled.is_active = False
        db.commit()
    results = [
        client.post(REQUEST, json={"email": address})
        for address in ("unknown@example.org", "disabled@example.org", "active@example.org", "active@example.org")
    ]
    assert all(r.status_code == 202 and r.json == results[0].json and r.cache_control.no_store for r in results)
    deliver(client)
    deliver(client)
    assert [address for address, _ in mailbox] == ["active@example.org"]


@pytest.mark.parametrize("unusable", ["expired", "attempts_exhausted"])
def test_expired_and_exhausted_codes_cannot_change_a_password(
    client, provision_user, mailbox, engine, unusable,
):
    email = "editor@example.org"
    original_password, _ = provision_user(client, email)
    client.post(REQUEST, json={"email": email})
    deliver(client)
    (_, code), = mailbox
    with Session(engine) as db:
        reset = db.exec(select(PasswordReset)).one()
        assert reset.code_digest and reset.code_digest != code
        assert code not in reset.model_dump().values()
        if unusable == "expired":
            reset.expires_at = datetime.now(UTC) - timedelta(seconds=1)
            db.commit()
    if unusable == "attempts_exhausted":
        wrong = str((int(code) + 1) % 100_000_000).zfill(8)
        for _ in range(5):
            assert confirm(client, email, wrong).status_code == 400
    rejected = confirm(client, email, code)
    assert rejected.status_code == 400
    assert rejected.json == confirm(client, "unknown@example.org", code).json
    assert client.post("/api/auth/login", json={"email": email, "password": original_password}).status_code == 200


def test_reset_source_quotas_apply_across_emails(client, provision_user, mailbox):
    email = "customer@example.org"
    provision_user(client, email)
    for i in range(10):
        response = client.post(REQUEST, json={"email": f"missing{i}@example.org"})
        assert response.status_code == 202
    limited = client.post(REQUEST, json={"email": email})
    assert limited.status_code == 202 and limited.json == response.json
    deliver(client)
    assert not mailbox

    second_source = {"REMOTE_ADDR": "192.0.2.7"}
    client.post(REQUEST, json={"email": email}, environ_overrides=second_source)
    deliver(client)
    (_, code), = mailbox
    for i in range(30):
        assert confirm(client, f"missing{i}@example.org", code).status_code == 400
    assert confirm(client, email, code).status_code == 400
    reset = client.post(CONFIRM, json={"email": email, "code": code, "new_password": NEW_PASSWORD},
                        environ_overrides=second_source)
    assert reset.status_code == 204


def test_failed_mail_delivery_never_activates_a_code_and_retries(
    client, provision_user, mailbox, monkeypatch, engine, caplog,
):
    email = "recipient@example.org"
    provision_user(client, email)
    accepted = client.post(REQUEST, json={"email": email})
    assert accepted.status_code == 202
    attempted = []

    def fail_send(settings, address, code):
        attempted.append(code)
        raise MailDeliveryError("SMTP delivery failed.")

    with monkeypatch.context() as patch:
        patch.setattr(recovery, "send_reset_code", fail_send)
        failed = client.application.test_cli_runner().invoke(args=["send-pending-resets"])
    assert failed.exit_code != 0 and len(attempted) == 1
    assert attempted[0] not in failed.output + caplog.text
    assert confirm(client, email, attempted[0]).status_code == 400
    deliver(client)
    assert not mailbox
    with Session(engine) as db:
        job = db.exec(select(PasswordReset)).one()
        job.next_delivery_at = datetime.now(UTC) - timedelta(seconds=1)
        db.commit()
    deliver(client)
    (_, code), = mailbox
    assert code not in caplog.text
    assert confirm(client, email, code).status_code == 204
