from werkzeug.http import parse_cookie
import pytest
from datetime import UTC, datetime, timedelta
from http.cookies import SimpleCookie

from sqlmodel import Session, select
from werkzeug.security import check_password_hash

from app.core.auth import CSRF_COOKIE_NAME, SESSION_COOKIE_NAME, issue_csrf_token
from app.models.identity import AccessSession, Account


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.parametrize("length,accepted", [(7, False), (8, True), (128, True), (129, False)])
def test_customer_registration_password_boundaries(client, engine, length, accepted):
    password = "x" * length
    response = client.post("/api/auth/register", json={"email": "boundary@example.org", "password": password})
    assert response.status_code == (202 if accepted else 422)
    with Session(engine) as db:
        account = db.exec(select(Account).where(Account.email == "boundary@example.org")).one_or_none()
        if accepted:
            assert account.role == "customer" and not account.email_verified
            assert account.password_hash.startswith("scrypt:")
            assert check_password_hash(account.password_hash, password)
        else:
            assert account is None


def test_credentials_and_session_lifecycle(client, engine, provision_user):
    password, first_token = provision_user(client, "operator", "admin")
    credentials = {"email": "OPERATOR@example.org", "password": password}
    new_session = client.post("/api/auth/login", json=credentials)
    assert new_session.status_code == 200
    second_token = parse_cookie(new_session.headers["Set-Cookie"])["meadi_session"]
    assert first_token != second_token
    with Session(engine) as db:
        account = db.exec(select(Account)).one()
        assert account.email == "operator@example.org" and account.role == "admin"
        assert account.password_hash != password and check_password_hash(account.password_hash, password)
        stored_tokens = db.exec(select(AccessSession.token_digest)).all()
        assert len(stored_tokens) == 2 and len(set(stored_tokens)) == 2
        assert {first_token, second_token}.isdisjoint(stored_tokens)
    cookies = SimpleCookie()
    for header in new_session.headers.getlist("Set-Cookie"):
        cookies.load(header)
    csrf_token = cookies[CSRF_COOKIE_NAME].value
    assert cookies[SESSION_COOKIE_NAME].value == second_token
    assert csrf_token == issue_csrf_token(second_token)
    # The cookie takes precedence over the different Bearer token. Both the
    # CSRF cookie and its matching header are required to revoke this session.
    assert client.post("/api/auth/logout", headers=bearer(first_token)).status_code == 403
    logged_out = client.post("/api/auth/logout", headers={
        **bearer(first_token), "X-CSRF-Token": csrf_token,
    })
    assert logged_out.status_code == 204
    assert client.get("/api/admin/books", headers=bearer(second_token)).status_code == 401
    assert client.get("/api/admin/books", headers=bearer(first_token)).status_code == 200
    with Session(engine) as db:
        remaining = db.exec(select(AccessSession)).one()
        remaining.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        db.commit()
    assert client.get("/api/admin/books", headers=bearer(first_token)).status_code == 401
    assert client.post("/api/auth/logout").status_code == 401


def test_cookie_logout_rejects_missing_or_wrong_csrf(client, provision_user):
    password, bearer_token = provision_user(client, "csrf-admin", "admin")
    bearer_client = client.application.test_client(use_cookies=False)
    assert bearer_client.get("/api/admin/books", headers=bearer(bearer_token)).status_code == 200
    login = client.post("/api/auth/login", json={
        "email": "csrf-admin@example.org", "password": password,
    })
    assert login.status_code == 200
    cookie_token = parse_cookie(login.headers["Set-Cookie"])["meadi_session"]
    assert client.post("/api/auth/logout").status_code == 403
    assert client.post("/api/auth/logout", headers={"X-CSRF-Token": "invalid"}).status_code == 403
    assert client.get("/api/auth/session").status_code == 204
    assert client.post("/api/auth/logout", headers={
        "X-CSRF-Token": issue_csrf_token(cookie_token),
    }).status_code == 204
    assert bearer_client.get("/api/admin/books", headers=bearer(cookie_token)).status_code == 401
    assert bearer_client.get("/api/admin/books", headers=bearer(bearer_token)).status_code == 200


def test_existing_token_observes_current_role_and_active_status(client, engine, provision_user):
    _, token = provision_user(client, "admin-reader", "admin")
    headers = bearer(token)
    assert client.get("/api/admin/books", headers=headers).status_code == 200
    with Session(engine) as db:
        account = db.exec(select(Account)).one()
        account.role = "customer"
        db.commit()
    assert client.get("/api/admin/books", headers=headers).status_code == 403
    with Session(engine) as db:
        account = db.exec(select(Account)).one()
        account.is_active = False
        db.commit()
    assert client.get("/api/admin/books", headers=headers).status_code == 401


def test_failed_logins_are_generic_and_temporarily_lock_account(client, engine, provision_user):
    password, _ = provision_user(client, "staff", "admin")
    denied = client.post("/api/auth/login", json={"email": "missing@example.org", "password": "wrong"})
    assert denied.status_code == 401
    for _ in range(5):
        response = client.post("/api/auth/login", json={"email": "staff@example.org", "password": "wrong"})
        assert response.status_code == 401 and response.json == denied.json
    credentials = {"email": "staff@example.org", "password": password}
    locked = client.post("/api/auth/login", json=credentials)
    assert locked.status_code == 401 and locked.json == denied.json
    with Session(engine) as db:
        account = db.exec(select(Account)).one()
        assert account.locked_until is not None
        account.locked_until = datetime.now(UTC) - timedelta(seconds=1)
        db.commit()
    assert client.post("/api/auth/login", json=credentials).status_code == 200


def test_cli_provisioning_cannot_promote_an_existing_account(client, provision_user):
    _, token = provision_user(client, "reader")
    runner = client.application.test_cli_runner()
    new_password = "example-replacement-password"
    result = runner.invoke(
        args=["create-user", "reader@example.org", "--role", "admin"], input=f"{new_password}\n{new_password}\n"
    )
    assert result.exit_code != 0
    assert client.get("/api/admin/books", headers=bearer(token)).status_code == 403
    login = client.post("/api/auth/login", json={"email": "reader@example.org", "password": new_password})
    assert login.status_code == 401


def test_public_registration_and_normalized_unique_email(client, engine):
    password = "a sample registration passphrase"
    first = {"email": "Reader@EXAMPLE.org", "password": password}
    result = client.post("/api/auth/register", json=first)
    assert result.status_code == 202 and result.cache_control.no_store
    duplicate = client.post("/api/auth/register", json={"email": "reader@example.org", "password": password + "!"})
    assert duplicate.status_code == result.status_code and duplicate.json == result.json
    with Session(engine) as db:
        account = db.exec(select(Account)).one()
        assert account.email == "reader@example.org" and account.role == "customer"
        assert account.email_verified is False
        assert check_password_hash(account.password_hash, password)
    logged_in = client.post("/api/auth/login", json=first)
    assert logged_in.status_code == 401
    assert not any(SESSION_COOKIE_NAME in header for header in logged_in.headers.getlist("Set-Cookie"))
    assert client.get("/api/auth/session").status_code == 401
    with Session(engine) as db:
        assert db.exec(select(AccessSession)).all() == []


def test_verified_customer_can_log_in_but_not_administer(client, provision_user):
    password, _ = provision_user(client, "verified-reader@example.org")
    logged_in = client.post("/api/auth/login", json={
        "email": "verified-reader@example.org", "password": password,
    })
    assert logged_in.status_code == 200
    assert any(SESSION_COOKIE_NAME in header for header in logged_in.headers.getlist("Set-Cookie"))
    assert client.get("/api/admin/books").status_code == 403


def test_registration_rejects_admin_role_and_invalid_credentials(client, engine):
    body = {"email": "reader@example.org", "password": "a sample registration passphrase"}
    for extra in ({"role": "admin"}, {"email": "reader"}, {"password": "short"}):
        assert client.post("/api/auth/register", json=body | extra).status_code == 422
    with Session(engine) as db:
        assert db.exec(select(Account)).all() == []


def test_link_existing_account_preserves_role_credentials_and_sessions(client, engine, provision_user):
    password, token = provision_user(client, "reserved@example.org", "admin")
    # Recreate a migrated account that already has a valid session and no mailbox.
    with Session(engine) as db:
        account = db.exec(select(Account)).one()
        old_hash, old_id = account.password_hash, account.id
        account.email, account.username = None, "legacy-operator"
        db.commit()
    runner = client.application.test_cli_runner()
    reserved_password, _ = provision_user(client, "reserved@example.org")
    conflict = runner.invoke(args=["set-user-email", "legacy-operator", "RESERVED@example.org"])
    assert conflict.exit_code != 0
    with Session(engine) as db:
        assert db.get(Account, old_id).email is None
    email = "office@example.org"
    result = runner.invoke(args=["set-user-email", "legacy-operator", email.upper()])
    assert result.exit_code == 0, result.output
    assert runner.invoke(args=["set-user-email", "legacy-operator", "other@example.org"]).exit_code != 0
    with Session(engine) as db:
        account = db.get(Account, old_id)
        assert account.email == email and account.username == "legacy-operator"
        assert account.password_hash == old_hash and account.role == "admin"
    assert client.get("/api/admin/books", headers=bearer(token)).status_code == 200
    assert client.post("/api/auth/login", json={"email": email, "password": password}).status_code == 200
    assert client.post("/api/auth/login", json={"email": email, "password": reserved_password}).status_code == 401
    assert client.post("/api/auth/login", json={"username": "legacy-operator", "password": password}).status_code == 422
