from datetime import UTC, datetime, timedelta
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlmodel import Session, select

from app.core import auth
from app.core.rate_limits import consume_auth_quota
from app.models.identity import Account, ResetRateLimit


def test_login_uses_cookies_without_exposing_session_in_json(client, provision_user):
    password, _ = provision_user(client, "cookie-admin", "admin")
    response = client.post("/api/auth/login", json={"email": "cookie-admin@example.org", "password": password})
    assert response.status_code == 200
    assert response.json == {"expires_in": 3600}
    assert response.cache_control.no_store
    cookie = client.get_cookie("meadi_session")
    assert cookie.http_only and cookie.same_site == "Strict"
    assert client.get("/api/auth/session").status_code == 204
    assert client.post("/api/auth/logout").status_code == 403
    assert client.post("/api/auth/logout", headers={"X-CSRF-Token": client.get_cookie("meadi_csrf").value}).status_code == 204
    assert client.get("/api/auth/session").status_code == 401


def test_login_limit_shared_between_workers_and_ignores_forwarded_ip(client, app_factory, monkeypatch):
    settings = client.application.extensions["meadi_settings"]
    settings.auth_login_limit = 2
    other_app = app_factory()
    other_app.extensions["meadi_settings"].auth_login_limit = 2
    calls = []
    monkeypatch.setattr(auth, "check_password_hash", lambda *args: calls.append(1) or False)
    body = {"email": "unknown@example.org", "password": "wrong"}
    assert client.post("/api/auth/login", json=body).status_code == 401
    assert other_app.test_client().post("/api/auth/login", json=body).status_code == 401
    blocked = client.post("/api/auth/login", json=body, headers={"X-Forwarded-For": "203.0.113.10"})
    assert blocked.status_code == 429 and int(blocked.headers["Retry-After"]) > 0
    assert blocked.cache_control.no_store and len(calls) == 2
    assert client.post("/api/auth/login", json=body, environ_overrides={"REMOTE_ADDR": "192.0.2.9"}).status_code == 401


def test_registration_quota_precedes_hashing_and_expires(client, engine, monkeypatch):
    client.application.extensions["meadi_settings"].auth_registration_limit = 1
    calls = []
    original = auth.hash_password
    monkeypatch.setattr(auth, "hash_password", lambda password: calls.append(1) or original(password))
    body = {"email": "first@example.org", "password": "a sufficiently long password"}
    assert client.post("/api/auth/register", json=body).status_code == 202
    blocked = client.post("/api/auth/register", json=body | {"email": "second@example.org"})
    assert blocked.status_code == 429 and len(calls) == 1
    with Session(engine) as db:
        assert len(db.exec(select(Account)).all()) == 1
        counter = db.exec(select(ResetRateLimit)).one()
        assert "127.0.0.1" not in counter.key and len(counter.key) == 64
        counter.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        db.add(counter)
        db.commit()
    assert client.post("/api/auth/register", json=body | {"email": "second@example.org"}).status_code == 202
    assert len(calls) == 2


def test_auth_scopes_independent_and_invalid_requests_count(client):
    settings = client.application.extensions["meadi_settings"]
    settings.auth_login_limit = settings.auth_registration_limit = 1
    assert client.post("/api/auth/login", json={}).status_code == 422
    assert client.post("/api/auth/login", json={}).status_code == 429
    assert client.post("/api/auth/register", json={}).status_code == 422
    assert client.post("/api/auth/register", json={}).status_code == 429


def test_concurrent_postgresql_quota_cannot_exceed_limit(client, engine):
    if engine.dialect.name != "postgresql":
        pytest.skip("requires --postgres")

    def attempt(_):
        with client.application.app_context():
            return consume_auth_quota("login", "192.0.2.50", 3, 900)

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(attempt, range(12)))
    assert results.count(0) == 3
    assert all(value > 0 for value in results if value != 0)
