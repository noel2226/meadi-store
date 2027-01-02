import os
import subprocess
import sys

import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine, inspect, text

from app import create_app
from app.core.config import Settings
from app.core.database import get_session


def test_env_file_and_process_overrides(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text(
        'DATABASE_URL=postgresql+psycopg://localhost/unused\nAPP_ENV=development\nCORS_ORIGINS=["https://shop.example"]\n',
        encoding="utf-8",
    )
    for key in ("DATABASE_URL", "APP_ENV", "CORS_ORIGINS"):
        monkeypatch.delenv(key, raising=False)
    loaded = Settings(_env_file=env_file)
    assert loaded.database_url == "postgresql+psycopg://localhost/unused"
    assert loaded.app_env == "development"
    assert loaded.cors_origins == ["https://shop.example"]
    monkeypatch.setenv("APP_ENV", "production")
    assert Settings(_env_file=env_file).app_env == "production"


@pytest.mark.parametrize("origin", ["*", "https://*.example", "http://dashboard.example", "https://store.example/admin"])
def test_production_dashboard_requires_an_exact_https_origin(origin):
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None, app_env="production", database_url="postgresql+psycopg://localhost/unused",
            admin_cors_origins=[origin],
        )


def test_production_schema_creation_is_explicit(engine):
    settings = Settings(_env_file=None, database_url="postgresql+psycopg://localhost/unused", app_env="production")
    app = create_app(settings, engine=engine)
    assert not inspect(engine).has_table("book")
    for _ in range(2):
        invocation = app.test_cli_runner().invoke(args=["init-db"])
        assert invocation.exit_code == 0, invocation.output
    assert inspect(engine).has_table("book")
    with engine.connect() as connection:
        assert connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()


@pytest.mark.parametrize("startup_file", ["wsgi.py", "passenger_wsgi.py"])
def test_passenger_entrypoint_in_a_fresh_interpreter(staged_backend, startup_file):
    env = os.environ | {
        "APP_ENV": "development",
        "FLASK_DEBUG": "1",
        "DATABASE_URL": "postgresql+psycopg://user:placeholder@127.0.0.1:1/unused",
    }
    env.pop("CORS_ORIGINS", None)
    result = subprocess.run(
        [sys.executable, "-I", "-c", """
import runpy
import sys
from flask import Flask
application = runpy.run_path(sys.argv[1])["application"]
assert isinstance(application, Flask)
assert application.debug is False
client = application.test_client()
health = client.get("/api/health", headers={"Origin": "https://meadistore.com"})
assert health.json == {"status": "ok"}
assert health.headers["Access-Control-Allow-Origin"] == "https://meadistore.com"
assert "Access-Control-Allow-Origin" not in client.get("/api/health", headers={"Origin": "http://localhost:3000"}).headers
assert client.post("/api/books", json={}).status_code == 401
assert client.get("/api/admin/books").status_code == 401
""", str(staged_backend / startup_file)],
        cwd=staged_backend.parent, env=env, text=True, capture_output=True, timeout=30,
    )
    assert result.returncode == 0, result.stderr


def test_invalid_startup_configuration_omits_sensitive_values(staged_backend):
    marker = "private-test-marker"
    env = os.environ | {"DATABASE_URL": f"postgresql+psycopg://user@localhost:{marker}/unused"}
    result = subprocess.run(
        [sys.executable, "-I", str(staged_backend / "passenger_wsgi.py")],
        cwd=staged_backend.parent, env=env, text=True, capture_output=True, timeout=30,
    )
    assert result.returncode != 0
    assert "Invalid production configuration" in result.stderr
    assert marker not in result.stdout + result.stderr


def test_production_postgresql_connection_respects_url():
    settings = Settings(
        _env_file=None,
        app_env="production",
        database_url="postgresql+psycopg://example@127.0.0.1:1/unused?connect_timeout=7&sslmode=require",
    )
    app = create_app(settings)
    with app.app_context():
        engine = get_session().get_bind()
        _, options = engine.dialect.create_connect_args(engine.url)
        assert int(options["connect_timeout"]) == 7
        assert options["sslmode"] == "require"
        assert engine.dialect.driver == "psycopg"


def test_development_database_recovers_without_restart(tmp_path):
    db_directory = tmp_path / "unavailable"
    url = f"sqlite:///{(db_directory / 'books.sqlite').as_posix()}"
    engine = create_engine(url)
    try:
        settings = Settings(_env_file=None, database_url="postgresql+psycopg://localhost/unused", app_env="development")
        client = create_app(settings, engine=engine).test_client()
        assert client.get("/api/books").status_code == 503
        db_directory.mkdir()
        response = client.get("/api/books")
        assert response.status_code == 200 and response.json == []
    finally:
        engine.dispose()


def test_admin_credentials_unset_and_fully_configured():
    base = dict(_env_file=None, app_env="development", database_url="postgresql+psycopg://localhost/unused")
    unset = Settings(**base)
    assert (unset.admin_username, unset.admin_email, unset.admin_password) == (None, None, None)
    configured = Settings(
        **base,
        admin_username="BookKeeper",
        admin_email="BOSS@Example.org",
        admin_password="a sufficient admin password",
    )
    assert configured.admin_username == "bookkeeper"
    assert configured.admin_email == "boss@example.org"
    assert configured.admin_password.get_secret_value() == "a sufficient admin password"


@pytest.mark.parametrize("partial", [
    {"admin_username": "operator"},
    {"admin_email": "boss@example.org"},
    {"admin_password": "a sufficient admin password"},
    {"admin_username": "operator", "admin_email": "boss@example.org"},
    {"admin_username": "operator", "admin_password": "a sufficient admin password"},
    {"admin_email": "boss@example.org", "admin_password": "a sufficient admin password"},
])
def test_partial_admin_credentials_are_rejected(partial):
    with pytest.raises(ValidationError, match="must be configured together"):
        Settings(
            _env_file=None, app_env="development",
            database_url="postgresql+psycopg://localhost/unused", **partial,
        )


@pytest.mark.parametrize("length,accepted", [(7, False), (8, False), (14, False), (15, True), (128, True), (129, False)])
def test_admin_bootstrap_password_policy_is_unchanged(length, accepted):
    values = dict(_env_file=None, database_url="postgresql+psycopg://localhost/unused",
                  admin_username="operator", admin_email="admin@example.org", admin_password="x" * length)
    if accepted:
        assert len(Settings(**values).admin_password.get_secret_value()) == length
    else:
        with pytest.raises(ValidationError):
            Settings(**values)
