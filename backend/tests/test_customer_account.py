"""Customer registration, verification, profile ownership and addresses."""

from werkzeug.http import parse_cookie
import pytest
from werkzeug.security import check_password_hash

from pydantic import SecretStr
from sqlmodel import Session, select

from app.core import verification
from app.core.auth import issue_csrf_token
from app.models.identity import AccessSession, Account
from app.models.customer import Customer, CustomerAddress


@pytest.mark.parametrize("length,accepted", [(7, False), (8, True), (128, True), (129, False)])
def test_customer_password_change_boundaries(client, engine, provision_user, length, accepted):
    email = "change-boundary@example.org"
    old_password, _ = provision_user(client, email)
    with Session(engine) as db:
        account = db.exec(select(Account).where(Account.email == email)).one()
        db.add(Customer(account_id=account.id))
        db.commit()
    assert client.post("/api/auth/login", json={"email": email, "password": old_password}).status_code == 200
    csrf = {"X-CSRF-Token": client.get_cookie("meadi_csrf").value}
    response = client.post("/api/customer/me/password", json={
        "current_password": old_password, "new_password": "x" * length,
    }, headers=csrf)
    assert response.status_code == (204 if accepted else 422)
    with Session(engine) as db:
        account = db.exec(select(Account).where(Account.email == email)).one()
        assert check_password_hash(account.password_hash, "x" * length if accepted else old_password)
        assert account.password_hash.startswith("scrypt:")
        sessions = db.exec(select(AccessSession).where(AccessSession.account_id == account.id)).all()
        assert bool(sessions) == (not accepted)
    assert client.get("/api/customer/me").status_code == (401 if accepted else 200)


def test_registration_verification_profile_and_address_ownership(client, engine, monkeypatch, provision_user):
    settings = client.application.extensions["meadi_settings"]
    client.application.extensions["meadi_settings"] = settings.model_copy(update={
        "smtp_host": "smtp.example.org", "smtp_from_email": "mail@example.org",
        "reset_code_secret": SecretStr("x" * 40),
    })
    delivered = []
    monkeypatch.setattr(verification, "send_verification_code", lambda _settings, email, code: delivered.append((email, code)))
    data = {"first_name": "Reader", "last_name": "Example", "email": "Reader@example.org",
            "phone": "+256 700 123456", "password": "a sample customer password"}
    result = client.post("/api/auth/register", json=data)
    assert result.status_code == 202 and result.json["verification_available"] is True
    with client.application.app_context():
        assert verification.send_pending_verifications(limit=10) == (1, 0)
    with Session(engine) as session:
        account = session.exec(select(Account).where(Account.email == "reader@example.org")).one()
        assert account.role == "customer" and not account.email_verified
    assert client.post("/api/auth/login", json={"email": data["email"], "password": data["password"]}).status_code == 401
    assert client.post("/api/auth/verify-email/confirm", json={"email": data["email"], "code": "invalid"}).status_code == 400
    assert client.post("/api/auth/verify-email/confirm", json={"email": data["email"], "code": delivered[0][1]}).status_code == 204
    assert client.post("/api/auth/verify-email/confirm", json={"email": data["email"], "code": delivered[0][1]}).status_code == 400
    login = client.post("/api/auth/login", json={"email": data["email"], "password": data["password"]})
    assert login.status_code == 200
    csrf = {"X-CSRF-Token": issue_csrf_token(parse_cookie(login.headers["Set-Cookie"])["meadi_session"])}
    profile = client.get("/api/customer/me")
    assert profile.status_code == 200 and profile.json["first_name"] == "Reader"
    assert "password_hash" not in profile.text and "token" not in profile.text
    assert client.patch("/api/customer/me", json={"phone": "+256 700 111111"}).status_code == 403
    assert client.patch("/api/customer/me", json={"role": "admin"}, headers=csrf).status_code == 422
    changed = client.patch("/api/customer/me", json={"phone": "+256 700 111111"}, headers=csrf)
    assert changed.status_code == 200 and changed.json["phone"] == "+256 700 111111"
    address = {"recipient_name": "Reader", "phone": "+256 700 111111", "country": "Uganda",
               "region": "Central", "city": "Kampala", "street_address": "Main Street",
               "is_default_shipping": True, "is_default_billing": True}
    created = client.post("/api/customer/me/addresses", json=address, headers=csrf)
    assert created.status_code == 201 and created.json["is_default_shipping"]
    address_id = created.json["id"]
    assert client.patch(f"/api/customer/me/addresses/{address_id}", json={"city": "Entebbe"}, headers=csrf).json["city"] == "Entebbe"
    assert client.get("/api/customer/me/addresses").json[0]["id"] == address_id
    provision_user(client, "another-reader@example.org", "customer")
    with Session(engine) as session:
        other = session.exec(select(Account).where(Account.email == "another-reader@example.org")).one()
        foreign_address = CustomerAddress(customer_id=other.id, **address)
        session.add(foreign_address)
        session.commit()
        foreign_id = foreign_address.id
    assert client.patch(f"/api/customer/me/addresses/{foreign_id}", json={"city": "Other"}, headers=csrf).status_code == 404
    assert client.delete(f"/api/customer/me/addresses/{foreign_id}", headers=csrf).status_code == 404
    assert client.delete(f"/api/customer/me/addresses/{address_id}", headers=csrf).status_code == 204
    assert client.get("/api/customer/me/addresses").json == []
    assert client.get("/api/admin/books").status_code == 403


def test_password_change_revokes_customer_session(client, provision_user):
    password, _ = provision_user(client, "profile@example.org", "customer")
    login = client.post("/api/auth/login", json={"email": "profile@example.org", "password": password})
    csrf = {"X-CSRF-Token": issue_csrf_token(parse_cookie(login.headers["Set-Cookie"])["meadi_session"])}
    result = client.post("/api/customer/me/password", json={"current_password": password,
        "new_password": "a replacement customer password"}, headers=csrf)
    assert result.status_code == 204
    assert any("meadi_session=;" in value for value in result.headers.getlist("Set-Cookie"))
    assert client.get("/api/customer/me").status_code == 401
    assert client.post("/api/auth/login", json={"email": "profile@example.org", "password": password}).status_code == 401
    assert client.post("/api/auth/login", json={"email": "profile@example.org", "password": "a replacement customer password"}).status_code == 200
