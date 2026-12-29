# Meadi Store Backend — Architecture and Flow Report

**Date:** 2026-12-28 · **Status:** Working-tree accurate · **Version:** 0.1.0

---

## Abstract

Meadi Store is an online bookstore for bilingual (English and Tigrinya) titles. Its backend is a single APIFlask application serving one public API to two browser frontends: an anonymous storefront and an authenticated administrator dashboard. PostgreSQL provides storage through SQLModel/SQLAlchemy 2 sessions; Alembic versions the schema; bearer sessions stored only as keyed digests provide stateless, revocable authentication; and two queued, worker-delivered one-time-code flows (password recovery and, newly, email verification) provide account life-cycle services with crash-safe, lease-based delivery semantics. This report documents the architecture as it exists in the working tree, including the partially integrated email-verification subsystem and the finalized single-administrator provisioning design, and distinguishes implemented behavior from designed behavior throughout.

---

## 1. Introduction

Meadi Store sells books described in both English and Tigrinya (Geʽez script), with prices in UGX and USD. The system has two human-facing clients that share one API and one database: the public storefront (anonymous catalog browsing) and the admin dashboard (authenticated catalog management). The backend is written in Python 3.12 and deploys under cPanel/Passenger.

Key technology choices:

- **APIFlask** — Flask plus OpenAPI generation, Pydantic input validation, and typed output serialization.
- **SQLModel / SQLAlchemy 2 / Psycopg 3** — declarative models, request-scoped sessions, PostgreSQL-only production.
- **Alembic** — reviewed, hand-written revision chain shared between the application, the CLI, and release operators.
- **Werkzeug scrypt** — password hashing with a fixed, explicit cost profile.
- **Outbox-style queued mail** — one-time codes are delivered by a lease-based worker using deterministic, secret-keyed codes, so email delivery is crash-safe without storing plaintext codes.

## 2. System Overview and Layering

The application follows a strict four-layer split:

| Layer | Location | Responsibility |
| --- | --- | --- |
| HTTP views | `backend/app/api/` | URL rules, request/response schemas, status codes |
| Services | `backend/app/services/`, `backend/app/core/recovery.py`, `backend/app/core/verification.py` | Transactions, predicates, delivery workers — HTTP-independent |
| Models | `backend/app/models/` | Table definitions, field validation, constraints |
| Storage | PostgreSQL (production) / SQLite (default test engine) | Rows, indexes, constraints |

**Entry points.** Three ways a process starts (Table 1):

1. **Development** — `flask --app app.main:app run` loads `create_app()` from the factory module.
2. **Production (cPanel Python selector)** — `wsgi.py` builds `Settings(app_env="production")` and constructs the same app object; configuration errors are raised as a redacted startup failure.
3. **Production (conventional Passenger)** — `passenger_wsgi.py` re-imports the same `application` object.
4. **Tests** — the factory is invoked with explicit settings and a disposable engine, exercising identical route/service code.

The application factory, `create_app()` (`app/__init__.py`), performs the following wiring, in order:

1. Construct `Settings` (environment + `backend/.env`, precedence: explicit arguments > process environment > file).
2. Construct the `APIFlask` instance (UTF-8 JSON, OpenAPI at `/openapi.json`, interactive docs at `/docs`).
3. Initialize CORS policies (Section 3).
4. Initialize the database engine, request-session factory, dev-mode schema auto-upgrade, error handlers, and session teardown.
5. Register CLI commands and blueprints (books, admin, auth, recovery).
6. Register the health endpoint and the global HTTP error formatter.

## 3. Configuration

`Settings` (`app/core/config.py`) centralizes all configuration. Notable policies:

- `DATABASE_URL` must be a PostgreSQL URL; the driver is normalized to `postgresql+psycopg`.
- `APP_ENV` (`development` | `production`, default `production`) switches CORS defaults, dev schema auto-upgrade, and a production-only 30-second statement timeout.
- `CORS_ORIGINS` and `ADMIN_CORS_ORIGINS` accept only exact origins (no wildcards, paths, credentials, or non-HTTPS dashboard origins in production).
- SMTP settings plus `RESET_CODE_SECRET` (minimum 32 characters) gate the mail flows through the `recovery_configured` predicate; empty strings coerce to `None`.
- **Administrator credentials** (new): `ADMIN_USERNAME`, `ADMIN_EMAIL`, `ADMIN_PASSWORD` — optional, all-or-nothing (a model validator rejects partial configuration), with username normalization (trim, lowercase, 1–64 characters, no whitespace), email normalization (trim, validate, lowercase, ≤ 254 characters), and the password stored as a `SecretStr` bounded by the application's 15–128 password policy. No defaults are shipped.

Two CORS extensions give the storefront read access to the public catalog and auth endpoints, and the dashboard write access with the `Authorization` header; `Vary: Origin` is added on API responses.

## 4. Persistence Layer

### 4.1 Catalog

A single `book` table holds bilingual fields (`title_en`/`title_ti`, `author_en`/`author_ti`, `description_en`/`description_ti`), a unique slug, fixed-precision `NUMERIC(12,2)` prices, a constrained format enum, stock quantity, an optional cover URL, `is_active` soft-hide, and a creation timestamp. Public queries filter on `is_active`; the admin inventory sees everything. Description size is capped at 65,535 UTF-8 bytes per language.

### 4.2 Identity and authentication tables

| Table | Purpose | Key constraints |
| --- | --- | --- |
| `meadi_account` | Accounts | unique `username`; unique `email`; `CHECK (role IN ('customer','admin'))`; `is_active` operator toggle; `email_verified` verification state; `failed_attempts`/`locked_until` login throttling |
| `access_session` | Bearer sessions | PK is the SHA-256 digest of the token; FK to account with `ON DELETE CASCADE`; `expires_at` |
| `password_reset` | Recovery queue (one row per account) | FK-as-PK; `requested_at` (also the deterministic-code salt); `next_delivery_at` (queue due-time and delivery lease); `delivery_attempts`; `code_digest` (HMAC, set only after successful send); `expires_at`; `failed_attempts` |
| `email_verification` | Verification queue (one row per account) | Identical shape to `password_reset` |
| `reset_rate_limit` | Generic per-key quota windows | `key` PK (`request:<ip>`, `confirm:<ip>`, `verify-request:<ip>`, `verify-confirm:<ip>`); `hits`; `expires_at` |

All child tables cascade-delete with the account. The schema is created exclusively through Alembic revisions: `0001_book_catalog`, `0002_identity`, `0003_email_auth`, `0004_email_verification`.

### 4.3 Migration policy

Revisions are hand-reviewed; downgrades refuse to destroy populated data (PostgreSQL `DO` blocks under `ACCESS EXCLUSIVE` locks; equivalent scalar checks elsewhere). Migration `0004` added `email_verified NOT NULL DEFAULT FALSE` and backfilled only rows the code paths prove were operator-created (`username IS NOT NULL OR role = 'admin'`), leaving all publicly registered customers unverified — the safety posture behind the verification subsystem (Section 8).

## 5. Request Lifecycle

A typical catalog request (Figure 1) proceeds as follows: the WSGI server calls the Flask app; APIFlask matches the route and validates the query via `BookQuery`; the view obtains the request-scoped session from the `book_session_factory` extension (cached on `flask.g`); the service builds the SQL; the database returns rows; the view serializes them through `BookRead`; teardown closes the session (rolling back any open transaction).

Error behavior is explicit and consistent:

- Missing/invalid credentials on management routes: `401`; authenticated non-admin: `403` (authorization runs before body parsing or resource lookup).
- Non-JSON writes: `415`; malformed JSON: `400`; invalid fields: `422` with field-level detail (input values hidden).
- Database failures are logged with exception type and SQLSTATE only (driver text may contain credentials) and surface as `503` with a fixed message; the health endpoint stays up.

## 6. Authentication and Authorization

### 6.1 Registration

`POST /api/auth/register` accepts a normalized email and a password (15–128 characters), forbids extra fields, and always creates `role="customer"`. The response is a fixed `202` regardless of outcome, and duplicate registrations return the same body (anti-enumeration). No verification step is performed at registration; the submitted password is only a placeholder until the inbox owner completes verification (Section 8).

### 6.2 Login and sessions

`POST /api/auth/login` exchanges credentials for a bearer token. `issue_token()` performs, in order: a row-locked (`FOR UPDATE`) account lookup; scrypt verification against a cached dummy hash when the account does not exist (timing equalization); inactivity and lockout checks; failure counting (5 failures lock the account for 15 minutes); and, on success, issuance of a 43-character `secrets.token_urlsafe(32)` token of which only the SHA-256 digest is stored in `access_session` with a 1-hour expiry.

The current working tree additionally gates issuance on `email_verified` — unverified accounts always receive the same generic `401`.

`verify_token()` re-reads `Account.id`, `Account.role`, `is_active`, and `email_verified` on **every** authenticated request, joined to the session row with an expiry check. Consequences: sessions are revocable server-side (logout deletes the row), role demotions and deactivations take effect on live tokens, and unverified accounts lose any pre-existing sessions at deploy time. Sessions are not cookies, so no CSRF surface exists.

### 6.3 Role enforcement

The entire admin surface is protected by a single blueprint-level guard: `@auth_required(bearer_auth, roles=["admin"])` in `before_request` on the `book_admin` blueprint. The database enforces the role domain with a `CHECK` constraint. The public registration path cannot set the role field; the role is read from the database row on every request.

### 6.4 Operator tooling

Two CLI commands currently exist: `create-user` (interactive provisioning, any role) and `set-user-email` (links a mailbox to a legacy username-only account, marking it verified). Per the finalized architecture (Section 9), `create-user` is slated for removal: there will be no CLI-based account provisioning.

## 7. Password Recovery

The recovery subsystem implements the following contract, pinned by `tests/test_recovery.py` and `tests/test_recovery_delivery.py`:

- **Request** (`POST /api/auth/password-reset/request`): fixed `202` for every outcome; queues a job only for active accounts; repeat requests coalesce; per-source quota of 10 requests/hour.
- **Delivery worker** (`flask send-pending-resets`): claims rows one at a time with `FOR UPDATE SKIP LOCKED`; writes a 5-minute lease to `next_delivery_at` and **commits before the SMTP call**, so no lock or transaction spans network I/O. Codes are **deterministic**: `HMAC-SHA256(RESET_CODE_SECRET, "reset:{account_id}:{requested_at}")` truncated to 8 digits — a retry after a crash between SMTP acceptance and the finalize commit resends the *same* code, so a delivered email is never invalidated. The digest (`HMAC(secret, code)`) and 10-minute expiry are committed only after the mail is accepted; a failed attempt leaves no activatable code. A worker whose lease expired is voided by a lease-ownership check in finalize, so a stale worker can neither overwrite a newer delivery nor delete a valid reset. Delivery failures back off exponentially (5 → 40 minutes, 5 attempts).
- **Confirm** (`POST /api/auth/password-reset/confirm`): generic `400` for every failure shape (wrong, expired, exhausted, quota-blocked); success requires the code against the row's digest (constant-time), then atomically replaces the password hash, clears login lockouts, deletes every session row, and consumes the reset row. Confirm quota: 30 attempts/hour per source.
- **Security properties**: codes never stored in plaintext and never logged; responses are uniform; unknown accounts take the same timing path.

## 8. Email Verification (In Progress)

### 8.1 Schema

Migration `0004` added `email_verified` to `meadi_account` and created `email_verification`, a structural twin of `password_reset` (Section 4.2). The backfill marks only operator-attested rows verified; every publicly registered customer — including any address an attacker registered on someone else's behalf — remains unverified.

### 8.2 Service design

`app/core/verification.py` mirrors the recovery service with three differences: the deterministic code uses the `verify:` HMAC purpose prefix; code digests use a `verify-code:` purpose prefix so a reset code can never satisfy a verification row even on a value collision; and the confirmation transaction performs the **anti-squatting takeover**: under the row lock, it replaces the registration placeholder hash with `hash_password(new_password)` supplied by the verifier, sets `email_verified = True`, clears lockout counters, deletes all sessions, and consumes the row — atomically. Roles are never read or written. The flow is: registration queues a verification email (or a re-registration of an existing unverified address re-queues one); the worker delivers it with the same lease/crash-safety machinery; the inbox owner confirms with a code and their own password. `send_verification_code()` in `app/core/mail.py` provides the message; `_deliver()` is the shared SMTP transport with fail-closed configuration checks.

### 8.3 Integration status

The service layer is complete and fully tested (`tests/test_verification.py`, 15 tests, including PostgreSQL-gated concurrency tests). The authentication gates exist on disk (`issue_token` and `verify_token` require `email_verified`). **Not yet integrated**: the API views for verification, registration-side queueing, the auth-provisioning alignment (operator-created accounts must be created verified), and the removal of the `create-user` CLI. Consequently six of seven tests in `tests/test_auth.py` currently fail at the provisioning fixture — the known, transitional cost of the gate landing before its companion change.

## 9. Administrator Architecture

The finalized design states: exactly **one** administrator, configured entirely in the private `.env` file (`ADMIN_USERNAME`, `ADMIN_EMAIL`, `ADMIN_PASSWORD`), with no CLI provisioning.

- `Settings` validates the triple all-or-nothing (Section 3).
- An `ensure_admin_account(settings)` function (designed, pending implementation in `app/core/auth.py`) will run once per application startup, after database initialization: no-op when no admin is configured; no-op when the admin already exists (preserving the current password hash across restarts, so later password-reset changes survive); fail-fast `ValueError` when the configured identity conflicts with an existing ordinary account or mismatches the existing administrator; creation otherwise — one `Account` row, `role="admin"`, active, verified, scrypt-hashed. Concurrent first boots resolve via the unique email constraint.
- The existing `create-user` command, the only other path that could create an administrator, is to be removed.

## 10. Security Considerations

| Threat | Mitigation | Notes |
| --- | --- | --- |
| Account enumeration | Uniform `202`/`400`/`401` bodies; dummy-hash timing equalization on login | Small timing residual on duplicate registration |
| Brute-forcing codes | 10⁸ code space, HMAC-keyed digests, 10-minute TTL, 5 attempts, per-source quotas | Codes never logged or stored in plaintext |
| Session theft | Digest-only storage, server-side revocation, 1-hour expiry, `no-store` caching | — |
| Login lockout abuse | Per-account lockout after 5 failures | Trade-off: a known email can be locked out by an attacker; no per-source login limit |
| SMTP crash windows | Deterministic codes + lease-based worker: retries resend the identical code; stale workers are voided | Requires the queue table shapes in Section 4.2 |
| Concurrency (quota counters, queues, confirms) | Row locks (`FOR UPDATE`, `SKIP LOCKED`), insert-conflict retries, lease-ownership verification | PostgreSQL semantics; SQLite is a sequential no-op |
| Credential/secret leakage | `SecretStr`, `repr=False`, `hide_input_in_errors`, SQLSTATE-only database logging, redacted startup errors | — |
| Cross-origin abuse | Exact-origin CORS allowlists, `Vary: Origin` | — |
| Squatted registrations | Verification with mandatory password replacement by the inbox owner; unverified accounts cannot authenticate | Section 8 |

Known current gaps: email verification is not yet reachable via the API; the administrator bootstrap is designed but not implemented; the `create-user` CLI still exists (and currently creates accounts the login gate rejects).

## 11. Testing and Verification

Two suites run against the same code: the default suite on an in-memory SQLite engine (fast), and `--postgres`, which provisions a disposable local PostgreSQL cluster (`initdb`/`pg_ctl`) and exercises real locking semantics, the migration lifecycle (including guarded downgrades, offline release SQL, and dynamic head verification), and Passenger entry points in fresh interpreters.

Coverage highlights: catalog CRUD and bilingual search; session lifecycle, revocation, role/active-state changes on live tokens, lockout; recovery request/confirm contracts, crash-retry, stale-lease and concurrent-worker races; the full verification service contract (15 tests); configuration validation (18 tests). Current suite status: all suites green **except** the six `tests/test_auth.py` failures caused by the transitional state described in Section 8.3.

## 12. Deployment

Production runs under cPanel/Passenger with Python 3.12 and a hash-pinned `requirements.txt` export. Release procedure: apply migrations with a schema-owning role (via `alembic upgrade head`, or pre-generated offline SQL executed from the panel); the Passenger login receives minimal table grants (`book` DML, `meadi_account` SELECT with column-level `UPDATE (failed_attempts, locked_until)`, `access_session` SELECT/INSERT/DELETE); secrets live in the panel environment or the private `.env`; both frontends serve over HTTPS with exact-origin CORS configuration. The mail worker runs as a scheduled `send-pending-resets` invocation (and, once integrated, its verification counterpart).

## 13. Current Status and Next Steps

Completed: catalog, authentication, recovery, delivery hardening (lease ownership, crash safety), migration `0004` with the attestation backfill, the verification service and mail transport, administrator configuration settings with all-or-nothing validation, and the dynamic migration-head test fix.

Next: implement `ensure_admin_account()` and wire it into the factory; remove the `create-user` CLI and migrate test fixtures to direct database provisioning; integrate the verification API views and registration-side queueing; align recovery to skip unverified accounts; update `.env.example`, CORS, and the deployment documentation.

---

## References

- Application factory: `backend/app/__init__.py`
- Configuration: `backend/app/core/config.py`
- Database lifecycle: `backend/app/core/database.py`, `backend/app/core/migrations.py`
- Authentication: `backend/app/core/auth.py`, `backend/app/api/auth.py`
- Authorization: `backend/app/api/books.py`
- Password recovery: `backend/app/core/recovery.py`, `backend/app/api/recovery.py`
- Email verification: `backend/app/core/verification.py`, `backend/app/core/mail.py`
- Models: `backend/app/models/identity.py`, `backend/app/models/book.py`
- Migrations: `backend/migrations/versions/0001…0004`
- Tests: `backend/tests/test_api.py`, `test_auth.py`, `test_recovery.py`, `test_recovery_delivery.py`, `test_verification.py`, `test_configuration.py`, `test_migrations.py`
- Deployment guide: `docs/DEPLOYMENT_REPORT.md`
