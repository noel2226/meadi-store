# Meadi Store

Meadi Store is an online bookstore for Tigrinya books. Its API serves English and Tigrinya (Geʽez script) titles, authors, and descriptions, with prices in UGX and USD. APIFlask provides input validation, OpenAPI, and interactive documentation. SQLModel and Psycopg 3 access the PostgreSQL catalog. Alembic versions its schema.

The customer website and admin dashboard will use the same API and PostgreSQL database. Anyone can browse the active catalog. In development and production, listing inactive books and changing the catalog require an authenticated account with the `admin` role.

## 1. Set up Python

Install uv and Python 3.12. From Bash at the repository root, run these commands.

```bash
uv sync --locked --all-packages
uv run --directory backend python --version
```

The workspace uses one root `.venv`. Select `.venv\Scripts\python.exe` as the VS Code interpreter on Windows. The root `uv.lock` pins dependencies. `backend/requirements.txt` is the production export for hosts that install packages with pip.

## 2. Configure local PostgreSQL

1. Start PostgreSQL on Windows and add its `bin` directory to your Bash PATH. For a fresh setup, create a local login and a UTF-8 database owned by that login. The first command prompts for the new role's password.

   ```bash
   createuser -h localhost -U postgres --pwprompt meadi_app
   createdb -h localhost -U postgres --owner=meadi_app --encoding=UTF8 --template=template0 meadi_store
   ```

2. Create the local environment file on a fresh checkout.

   ```bash
   if [ ! -e backend/.env ]; then cp backend/.env.example backend/.env; fi
   ```

3. Edit the private `backend/.env` with your local database login and percent-encoded password. Process environment variables take precedence. Set `CORS_ORIGINS` to the customer website's origin and `ADMIN_CORS_ORIGINS` to the dashboard's origin. These JSON arrays control cross-origin browser access. The API checks the caller's credentials and current role on each management request.

   ```dotenv
   DATABASE_URL=postgresql+psycopg://meadi_app:password@localhost:5432/meadi_store
   APP_ENV=development
   CORS_ORIGINS=["http://localhost:3000"]
   ADMIN_CORS_ORIGINS=["http://localhost:3001"]
   ```

## 3. Migrate and start the backend

Run these commands from the repository root in Bash.

```bash
uv run --directory backend python test_db_connection.py
uv run --directory backend alembic upgrade head
uv run --directory backend python -m flask --app app.main:app run --port 8000
```

The probe verifies connectivity with `SELECT 1`. The development app also applies pending revisions during initialization, retrying on a later catalog request if the database was unavailable. Passenger always leaves schema changes to the release operator. Open [API health](http://127.0.0.1:8000/api/health) or [interactive docs](http://127.0.0.1:8000/docs).

### Change the schema

Bring your disposable development database to the current head. Edit the SQLModel and import any new table model in `app/models/__init__.py`. Generate a revision, then read both `upgrade()` and `downgrade()` under `backend/migrations/versions/`. Review generated drops, renames, and changes to populated columns before applying.

```bash
cd backend
uv run alembic revision --autogenerate -m "describe your model change"
# After reviewing the generated revision
uv run alembic upgrade head
uv run alembic current
uv run alembic check
```

To exercise a reviewed rollback in a disposable database, run `uv run alembic downgrade -1`, then `uv run alembic upgrade head`. Stop the development server while doing this because development startup applies pending revisions. An existing unversioned catalog requires the adoption procedure in the deployment report.

### Move existing book covers into PostgreSQL

Apply revision `0006_book_cover_bytes` before deploying the database-backed cover endpoint. Then copy the old `uploads/book-covers` directory to the release server and run the import command against that environment's database:

```bash
cd backend
uv run alembic upgrade head
uv run python -m flask --app app migrate-book-covers --directory /path/to/old/book-covers
```

The import validates each image, copies it into PostgreSQL, keeps existing book cover URLs and associations, and leaves the files untouched. It is safe to rerun; a conflicting file or missing referenced cover stops the import. Verify the public cover URLs before removing any old files manually. New uploads and public image requests use PostgreSQL only.

## 4. Create an admin and try the catalog

From a second Bash terminal at the repository root, run the provisioning command against the migrated local database. Choose a username for the operator and enter the password at the hidden prompts. The default role is `customer`, so pass `--role admin` explicitly for a dashboard operator.

```bash
uv run --directory backend python -m flask --app app.main:app create-user catalog-editor --role admin
```

1. Open the local `/docs` and submit your username and password as JSON to `POST /api/auth/login`. Use the returned `access_token` in Swagger's **Authorize** dialog for the bearer scheme.
2. Submit the bilingual example under `POST /api/books`. A successful request returns `201` with the generated ID and slug. Reusing the slug returns `409`.
3. Search `GET /api/books` for `ዛንታታት` or `Selam`, optionally adding `category=fiction`. The public list and slug lookup only show active books. An admin can use `GET /api/admin/books` to find both active and inactive records.
4. Use the numeric ID for `PATCH /api/books/{book_id}` or `DELETE /api/books/{book_id}`. For example, patching `{"stock_quantity":0,"price_usd":"8.99"}` preserves the existing translations. A successful deletion returns `204`.
5. Call `POST /api/auth/logout` with the same bearer token to revoke the session, then clear Swagger's authorization. A missing, expired or revoked token receives `401` on protected routes. An authenticated customer receives `403` on admin routes.

The dashboard should keep the access token in memory, send it as `Authorization: Bearer <access_token>` over HTTPS, discard it on logout, and request a new login after expiry. `expires_in` is expressed in seconds. The public storefront can fetch the active catalog without credentials.

## 5. Run the tests

```bash
uv run --directory backend python -m pytest -q tests
uv run --directory backend python -m pytest -q tests --postgres
```

## Customer storefront launch configuration

Configure the frontend build with `frontend/.env` (copy from `.env.example`).
Set `VITE_API_BASE_URL` to the public API origin when the storefront and API
are hosted on different origins; otherwise leave it blank to use the current
origin in production. Set contact values only to the store's real destinations:
email, a phone number, an international WhatsApp number, and HTTPS profile URLs
for Instagram, Facebook, and Telegram. Rebuild the frontend after changing
Vite environment variables. The contact page renders only configured values.

For production, set `APP_ENV=production`, the production PostgreSQL `DATABASE_URL`,
SMTP host/port/security/from address and credentials, a private `RESET_CODE_SECRET`,
and exact HTTPS JSON arrays for `CORS_ORIGINS` and `ADMIN_CORS_ORIGINS` in the
private backend environment or cPanel settings. Apply reviewed schema updates
before restart with `python -m alembic upgrade head`; Passenger startup does not
run migrations. Use the application interpreter and the same private environment
for the scheduled mail commands below; configure cPanel cron at an operator-chosen
interval and monitor their delivered/failed output:

```bash
python -m flask --app wsgi:application send-pending-verifications --limit 100
python -m flask --app wsgi:application send-pending-resets --limit 100
```

The public storefront currently supports configured manual payment records only.
Read [payment provider readiness](docs/PAYMENT_INTEGRATIONS.md) before enabling
online methods. In the local database, no delivery provider is priced for UGX or
USD, so physical-book checkout is blocked until the operator configures those
fees. Do not enter guessed shipping or payment credentials.

The default suite uses an in-memory database for fast API checks. The second command requires PostgreSQL's `initdb` and `pg_ctl` on PATH and starts its own temporary loopback cluster. It exercises the API, revision generation, release SQL, upgrades, downgrades and data protection against PostgreSQL.

## Project layout

| Path | Purpose |
| --- | --- |
| `backend/app/` | Flask factory, HTTP routes, configuration, database sessions, models, request schemas, and catalog operations |
| `backend/wsgi.py`, `backend/passenger_wsgi.py` | Public WSGI application and conventional Passenger loader |
| `backend/tests/` | Automated regression tests |
| `backend/alembic.ini`, `backend/migrations/` | Migration configuration, generation template and versioned schema history |
| `backend/requirements.txt` | Locked runtime packages for pip on Truehost |
| `docs/ARCHITECTURE.md` | Request flow, data model, and frontend integration |
| `docs/DEPLOYMENT_REPORT.md` | Migration work, verification results, and the step-by-step Truehost procedure |

Read the [architecture guide](docs/ARCHITECTURE.md) for the request flow and the [work and deployment report](docs/DEPLOYMENT_REPORT.md) before setting up cPanel.
# Newsletter subscriptions

Visitors can request newsletter updates without a customer account. The system
uses double opt-in: `POST /api/newsletter/subscribe` records consent and sends
a confirmation message, `GET /api/newsletter/confirm?token=...` confirms it,
and `POST /api/newsletter/unsubscribe` processes the secure unsubscribe token.
Only confirmed subscribers are included in the administrator CSV export.

Apply the newsletter schema with the normal Alembic upgrade (`alembic upgrade
head` or the deployed `flask init-db` release command). Configure
`NEWSLETTER_TOKEN_SECRET` with a fresh random value and set
`STOREFRONT_BASE_URL` to the exact public site URL. Configure the existing SMTP
variables (`SMTP_HOST`, `SMTP_PORT`, `SMTP_SECURITY`, `SMTP_FROM_EMAIL`, and,
when required, `SMTP_USERNAME`/`SMTP_PASSWORD`). Keep the same settings in the
web app and mail worker environment. The web app attempts initial delivery;
retry queued mail from cron with `flask send-pending-newsletter-confirmations`.
SMTP must be tested with the actual production mailbox before launch.

Administrator subscriber reporting is at `/adminmeadi/newsletter`, backed by
the authenticated `/api/admin/newsletter/subscribers` endpoints. The public
privacy page now describes email/consent collection, confirmation, and the
unsubscribe link; publish and review the full privacy policy before launch.

