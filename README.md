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
