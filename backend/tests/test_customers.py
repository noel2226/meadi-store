"""Customer administration, address ownership, and session safety."""

from werkzeug.http import parse_cookie

from sqlmodel import Session, select

from app.models.customer import Customer, CustomerAddress
from app.models.identity import Account
from app.core.auth import hash_password


def details():
    return {"first_name": "Selam", "last_name": "Tesfay", "email": "Selam@Example.org", "phone": "+256 700 123456"}


def address():
    return {"recipient_name": "Selam Tesfay", "phone": "+256 700 123456", "country": "Uganda",
            "region": "Central", "city": "Kampala", "street_address": "Main Street 1",
            "address_type": "home", "is_default_shipping": True, "is_default_billing": True}


def test_customer_lifecycle_and_address_defaults(admin_client, engine):
    created = admin_client.post("/api/admin/customers", json=details())
    assert created.status_code == 201, created.text
    customer = created.json
    assert customer["email"] == "selam@example.org" and customer["status"] == "active"
    assert customer["email_verified"] is False and customer["addresses"] == []
    assert "password_hash" not in created.text and "token" not in created.text
    duplicate = admin_client.post("/api/admin/customers", json=details())
    assert duplicate.status_code == 409
    listed = admin_client.get("/api/admin/customers", query_string={"search": "Selam", "status": "active"})
    assert listed.status_code == 200 and listed.json["total"] == 1
    assert listed.json["overview"]["active"] == 1
    assert admin_client.get("/api/admin/customers", query_string={"search": "Selam Tesfay"}).json["total"] == 1
    path = f"/api/admin/customers/{customer['id']}"
    first = admin_client.post(path + "/addresses", json=address())
    assert first.status_code == 201, first.text
    second = admin_client.post(path + "/addresses", json=address() | {
        "recipient_name": "Other", "is_default_shipping": True, "is_default_billing": False,
    })
    assert second.status_code == 201, second.text
    addresses = admin_client.get(path + "/addresses").json
    assert sum(item["is_default_shipping"] for item in addresses) == 1
    assert sum(item["is_default_billing"] for item in addresses) == 1
    assert admin_client.patch(path + "/addresses/" + str(first.json["id"]),
                              json={"is_default_shipping": True}).status_code == 200
    assert admin_client.delete(path + "/addresses/" + str(second.json["id"])).status_code == 204
    assert admin_client.patch(path, json={"first_name": "New"}).json["last_name"] == "Tesfay"
    assert admin_client.patch(path + "/status", json={"status": "suspended"}).json["status"] == "suspended"
    with Session(engine) as session:
        assert session.get(Account, customer["id"]).is_active is False
        assert session.get(Customer, customer["id"]).first_name == "New"
    assert admin_client.patch(path + "/status", json={"status": "active"}).json["status"] == "active"
    assert admin_client.patch(path + "/status", json={"status": "deactivated"}).json["status"] == "deactivated"


def test_customer_admin_only_and_address_ownership(client, admin_client, provision_user):
    created = admin_client.post("/api/admin/customers", json=details()).json
    path = f"/api/admin/customers/{created['id']}"
    anonymous = client.application.test_client(use_cookies=False)
    assert anonymous.get("/api/admin/customers").status_code == 401
    assert anonymous.post("/api/admin/customers", json=details()).status_code == 401
    _, token = provision_user(client, "ordinary", "customer")
    customer = client.application.test_client(use_cookies=False)
    assert customer.get(path, headers={"Authorization": f"Bearer {token}"}).status_code == 403
    other = admin_client.post("/api/admin/customers", json=details() | {"email": "other@example.org"}).json
    assert admin_client.patch(path, json={"email": "OTHER@example.org"}).status_code == 409
    assert admin_client.get(path).json["email"] == "selam@example.org"
    created_address = admin_client.post(path + "/addresses", json=address()).json
    other_path = f"/api/admin/customers/{other['id']}/addresses/{created_address['id']}"
    assert admin_client.patch(other_path, json={"city": "Gulu"}).status_code == 404
    assert admin_client.delete(other_path).status_code == 404


def test_registration_creates_profile(client, engine):
    response = client.post("/api/auth/register", json={
        "email": "reader@example.org", "password": "A sufficiently long private password 123",
    })
    assert response.status_code == 202
    with Session(engine) as session:
        account = session.exec(select(Account).where(Account.email == "reader@example.org")).one()
        profile = session.get(Customer, account.id)
        assert profile is not None and profile.status == "active"


def test_suspension_revokes_existing_customer_session(admin_client, engine):
    created = admin_client.post("/api/admin/customers", json=details()).json
    password = "A sufficiently long customer password"
    with Session(engine) as session:
        account = session.get(Account, created["id"])
        account.password_hash = hash_password(password)
        account.email_verified = True
        session.commit()
    customer_client = admin_client.application.test_client(use_cookies=False)
    login = customer_client.post("/api/auth/login", json={"email": "selam@example.org", "password": password})
    assert login.status_code == 200
    token = parse_cookie(login.headers["Set-Cookie"])["meadi_session"]
    assert admin_client.get(f"/api/admin/customers/{created['id']}").json["last_login_at"]
    assert admin_client.patch(f"/api/admin/customers/{created['id']}/status",
                              json={"status": "suspended"}).status_code == 200
    assert customer_client.post("/api/auth/logout", headers={"Authorization": f"Bearer {token}"}).status_code == 401
