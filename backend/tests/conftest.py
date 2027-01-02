"""Portable API tests, with an optional disposable real PostgreSQL cluster."""

from werkzeug.http import parse_cookie

import secrets
from pathlib import Path
import shutil
import socket
import subprocess
from uuid import uuid4

import psycopg
from psycopg import sql
import pytest
from sqlalchemy import create_engine
from sqlalchemy.engine import URL
from sqlalchemy.pool import StaticPool
from sqlmodel import Session

from app import create_app
from app.core.auth import hash_password
from app.core.config import Settings
from app.models.identity import Account


@pytest.fixture
def app_factory(engine):
    def make_app(mode="development"):
        settings = Settings(
            _env_file=None,
            app_env=mode,
            database_url="postgresql+psycopg://localhost/unused",
            cors_origins=["https://store.example"],
            admin_cors_origins=["https://dashboard.example"],
        )
        return create_app(settings, engine=engine)

    return make_app


@pytest.fixture
def client(app_factory):
    return app_factory().test_client()


@pytest.fixture
def provision_user(engine):
    """Seed a verified test account and obtain a bearer token via real login."""
    def provision(client, email, role="customer"):
        if "@" not in email:
            email = f"{email}@example.org"
        password = secrets.token_urlsafe(24)
        with Session(engine) as session:
            session.add(Account(email=email, role=role, email_verified=True, password_hash=hash_password(password)))
            session.commit()
        # Keep login cookies off the caller so its explicit bearer (or anonymous) requests stay independent.
        login_client = client.application.test_client(use_cookies=False)
        response = login_client.post("/api/auth/login", json={"email": email, "password": password})
        assert response.status_code == 200, response.text
        assert response.json["expires_in"] > 0 and "access_token" not in response.json
        assert response.cache_control.no_store
        return password, parse_cookie(response.headers["Set-Cookie"])["meadi_session"]

    return provision


@pytest.fixture
def admin_client(client, provision_user):
    _, token = provision_user(client, "test-admin", "admin")
    client.environ_base["HTTP_AUTHORIZATION"] = f"Bearer {token}"
    return client


def pytest_addoption(parser):
    parser.addoption("--postgres", action="store_true", help="Run catalog tests on a temporary PostgreSQL server.")


@pytest.fixture
def staged_backend(tmp_path):
    backend = Path(__file__).resolve().parents[1]
    staged = tmp_path / "release" / "backend"
    for directory in ("app", "migrations"):
        shutil.copytree(backend / directory, staged / directory, ignore=shutil.ignore_patterns("__pycache__"))
    for name in ("alembic.ini", "passenger_wsgi.py", "wsgi.py", "test_db_connection.py"):
        shutil.copy2(backend / name, staged / name)
    return staged


@pytest.fixture(scope="session")
def postgres_server(tmp_path_factory):
    initdb = shutil.which("initdb")
    pg_ctl = shutil.which("pg_ctl")
    if not initdb or not pg_ctl:
        pytest.fail("--postgres requires the PostgreSQL bin directory on PATH")
    scratch = tmp_path_factory.mktemp("postgres")
    cluster = scratch / "data"
    password = secrets.token_urlsafe(24)
    pwfile = scratch / "password"
    pwfile.write_text(password, encoding="ascii")
    try:
        subprocess.run(
            [initdb, "-D", cluster, "--username=meadi_test", "--auth=scram-sha-256",
             "--encoding=UTF8", "--locale=C", "--pwfile", pwfile],
            check=True, timeout=120,
        )
    finally:
        pwfile.unlink()
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    subprocess.run(
        [pg_ctl, "-D", cluster, "-l", scratch / "server.log", "-o",
         f"-h 127.0.0.1 -p {port} -c unix_socket_directories=", "-w", "start"],
        check=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=90,
    )
    try:
        yield URL.create("postgresql+psycopg", username="meadi_test", password=password,
                         host="127.0.0.1", port=port, database="postgres")
    finally:
        subprocess.run([pg_ctl, "-D", cluster, "-m", "fast", "-w", "stop"],
                       check=True, capture_output=True, timeout=90)


@pytest.fixture
def engine(request):
    if request.config.getoption("--postgres"):
        admin = request.getfixturevalue("postgres_server")
        dbname = "catalog_" + uuid4().hex
        with psycopg.connect(host=admin.host, port=admin.port, user=admin.username,
                             password=admin.password, dbname=admin.database, autocommit=True) as conn:
            conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(dbname)))
        db = create_engine(admin.set(database=dbname))
    else:
        # A test double injected into the app, never a configured backend.
        db = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    try:
        yield db
    finally:
        db.dispose()
