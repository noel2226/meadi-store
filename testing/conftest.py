"""Isolated order tests use the same Flask factory and a disposable database."""

from werkzeug.http import parse_cookie

import secrets

import pytest
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool
from sqlmodel import Session

from app import create_app
from app.core.auth import hash_password
from app.core.config import Settings
from app.models.customer import Customer, CustomerAddress
from app.models.identity import Account


@pytest.fixture
def engine():
    database = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    try:
        yield database
    finally:
        database.dispose()


@pytest.fixture
def client(engine):
    settings = Settings(_env_file=None, app_env="development",
                        database_url="postgresql+psycopg://localhost/unused",
                        cors_origins=["https://store.example"],
                        admin_cors_origins=["https://dashboard.example"])
    return create_app(settings, engine=engine).test_client()


@pytest.fixture
def signed_in(engine, client):
    def sign_in(role):
        email = f"{secrets.token_hex(6)}@example.org"
        password = secrets.token_urlsafe(24)
        with Session(engine) as session:
            account = Account(email=email, role=role, password_hash=hash_password(password), email_verified=True)
            session.add(account)
            session.commit()
            account_id = account.id
        auth_client = client.application.test_client(use_cookies=False)
        response = auth_client.post("/api/auth/login", json={"email": email, "password": password})
        assert response.status_code == 200, response.text
        auth_client.environ_base["HTTP_AUTHORIZATION"] = f"Bearer {parse_cookie(response.headers['Set-Cookie'])['meadi_session']}"
        return auth_client, account_id
    return sign_in


@pytest.fixture
def admin_client(signed_in):
    return signed_in("admin")[0]


@pytest.fixture
def customer_record(engine):
    with Session(engine) as session:
        account = Account(email=f"reader-{secrets.token_hex(5)}@example.org", role="customer",
                          password_hash=hash_password(secrets.token_urlsafe(24)), email_verified=True)
        session.add(account)
        session.flush()
        session.add(Customer(account_id=account.id, first_name="Selam", last_name="Tesfay", phone="+256700123456"))
        session.flush()
        address = CustomerAddress(customer_id=account.id, recipient_name="Selam Tesfay", phone="+256700123456",
                                  country="Uganda", region="Central", city="Kampala", street_address="Book Street 4",
                                  address_type="home", is_default_shipping=True, is_default_billing=True)
        session.add(address)
        session.commit()
        return account.id, address.id
