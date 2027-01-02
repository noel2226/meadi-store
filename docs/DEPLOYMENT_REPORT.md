[Security release requirements](SECURITY_DEPLOYMENT.md) cover the current cookie login contract, shared authentication quotas, SMTP diagnostics, and staging checks. Apply these alongside the deployment steps below.

# Meadi backend deployment report

Meadi serves its bilingual bookstore catalog through one APIFlask application under Passenger. The customer website reads the active catalog. The admin dashboard authenticates to the same API to manage books. PostgreSQL stores the books, accounts and sessions. A release operator applies Alembic revisions before switching application versions.

## What happens in a release

1. A developer changes a SQLModel table and imports any new table classes in `backend/app/models/__init__.py`. Alembic loads this registry from `migrations/env.py` and compares the models with the developer's PostgreSQL database.
2. The developer generates and reviews a revision. Each revision records its parent and implements the upgrade and downgrade. The baseline creates the bilingual catalog, unique slug, fixed-precision prices, format constraint and time-zone-aware creation timestamp. Revisions are shipped with the application.
3. In staging, the operator applies the revision using a schema-owning account. PostgreSQL executes the baseline in a transaction. Alembic records the resulting revision in `alembic_version`. The live migration command checks the current revision inside an advisory lock to serialize competing release commands.
4. Passenger loads `wsgi.py`, which constructs the Flask app in production mode. Restarting the worker issues no schema commands. The request-scoped SQLModel sessions, read routes, production CORS allowlist and disabled debug setting follow the existing application flow. [Function-by-function walkthrough](ARCHITECTURE.md)

## 1. Verify the release locally

From Bash at the repository root, use the workspace interpreter. The PostgreSQL test needs `initdb` and `pg_ctl` on PATH.

```bash
uv sync --locked --all-packages
uv run --directory backend python -m pytest -q tests --postgres
uv export --locked --package meadi-store-backend --no-dev --no-emit-project --format requirements-txt --output-file backend/requirements.txt
```

The PostgreSQL suite uses a disposable loopback cluster. It checks the connection probe, English/Tigrinya reads and writes, Passenger startup, release SQL, model drift detection, revision generation, upgrade, rollback and preservation of existing rows. The local release check also installed the hashed runtime export for the CPython 3.12 Linux x86-64 manylinux2014 target. Confirm installation and HTTP behavior again in your hosting account.

## 2. Prepare staging in cPanel

1. In **PostgreSQL Database Wizard**, create a staging database and user. Use the full names cPanel displays, including account prefixes. Confirm the host, port, server version, SSL requirements and UTF-8 encoding with TrueHost. In the database SQL console, `SHOW server_encoding;` should return `UTF8`. The provider controls availability of the wizard. [cPanel PostgreSQL Database Wizard](https://docs.cpanel.net/cpanel/databases/postgresql-database-wizard/)
2. Use a migration role that owns the application tables and can create objects in the target schema. Use distinct staging and production databases. Give the migration tool and the worker the same database and schema search path. The worker's database role needs the grants listed below once the tables exist.
3. Use the reviewed checkout's `backend/` as the private application root outside `public_html`. For a manual upload, take `app/`, `migrations/`, `alembic.ini`, `requirements.txt`, `wsgi.py`, `passenger_wsgi.py` and `test_db_connection.py` from that same revision. Exclude local secrets, caches and virtual environments. The pre-existing `dist/meadi-cpanel.zip` predates this release. [cPanel Git deployment workflow](https://docs.cpanel.net/knowledge-base/web-services/guide-to-git-deployment/)
4. Open **Setup Python App**, select Python 3.12, the private application root, and the API hostname mounted at `/`. Set startup file `wsgi.py` and entry point `application`. The conventional `passenger_wsgi.py` loader imports that same callable. Install `requirements.txt` using the panel's package installer. [TrueHost Flask setup](https://docs.truehost.com/docs/core-services/web-hosting/how-to-deploy-a-flask-app-in-cpanel)
5. Set `DATABASE_URL` privately in the panel using the form `postgresql+psycopg://USER:PASSWORD@HOST:PORT/DATABASE`. Percent-encode reserved characters in URL credentials. For a remote TLS endpoint, use the host and CA supplied by the provider with `sslmode=verify-full` and its `sslrootcert` path. Set `APP_ENV=production`, `CORS_ORIGINS` to the customer website's exact HTTPS origins, and `ADMIN_CORS_ORIGINS` to the separate dashboard's exact HTTPS origins. Both origin settings are JSON arrays. The admin list defaults to empty in production. Serve the API and both frontends over HTTPS. Passenger forces production mode. The private `.env` beside `wsgi.py` is also supported. Panel process variables take precedence. [OWASP REST security guidance](https://cheatsheetseries.owasp.org/cheatsheets/REST_Security_Cheat_Sheet.html#https)

## 3. Apply the schema

**If a command runner is available**, use the cPanel Python app's interpreter in the application root. Supply the staging migration role's `DATABASE_URL` privately to this process. The following commands validate connectivity, apply all pending revisions, and show the recorded revision.

```bash
python test_db_connection.py
python -m alembic upgrade head
python -m alembic current
```

**Without shell access**, generate a SQL script from the tested release on your local machine. For a fresh database, run this from the repository root.

```bash
uv run --directory backend alembic upgrade base:head --sql > meadi-release.sql
```

Inspect the SQL, select the target database in phpPgAdmin, and execute the whole script in a single session under the schema owner. It includes transaction boundaries, the changes and the version-table update. Confirm `SELECT version_num FROM alembic_version;` matches the release head. For subsequent releases, first read the installed revision, then generate `alembic upgrade CURRENT_REV:TARGET_REV --sql` with the actual IDs. Offline scripts rely on the operator to verify that starting revision. If the account lacks a SQL console, provide the reviewed script and target revision to TrueHost for execution. [cPanel phpPgAdmin](https://docs.cpanel.net/cpanel/databases/phppgadmin/)

**If books already exist**, back up the catalog and verify the backup can be restored into staging. An unversioned PostgreSQL `book` table causes the baseline to stop. Compare a schema-only dump with a fresh baseline database, including columns, defaults, primary key and sequence, nullability, constraints and timestamp semantics. Only after confirming an exact match may the owner run `python -m alembic stamp 0001_book_catalog` then `python -m alembic upgrade head`. Stamping records an assertion about the schema. Resolve differences with a reviewed migration on a copy before adopting it. If moving rows from the previous database service, import a validated export into a fresh staging baseline, preserve IDs, advance the ID sequence past imported values, and verify counts, translations, prices and timestamps before cutover.

## 4. Grant runtime access and provision an operator

After migrating, grant the Passenger database login the privileges below in the target database and schema. If the previous worker used a read-only database login, update its grants before restarting. These database privileges are distinct from the application role assigned to each human operator. [PostgreSQL privilege syntax](https://www.postgresql.org/docs/current/sql-grant.html)

| Database object | Passenger login privileges |
| --- | --- |
| Target database and schema | `CONNECT` on the database and `USAGE` on the schema |
| `book` and its ID sequence | `SELECT, INSERT, UPDATE, DELETE` on the table and `USAGE` on the sequence |
| `meadi_account` | `SELECT` on the table and column-level `UPDATE (failed_attempts, locked_until)` for sign-in throttling |
| `reset_rate_limit` | `SELECT, INSERT, UPDATE, DELETE` for shared authentication and recovery quotas |
| `access_session` | `SELECT, INSERT, DELETE` to verify, issue and revoke sessions |

The single administrator is provisioned from the private administrator environment settings on startup. Existing matching administrator credentials are preserved. The worker needs the provisioning privileges on initial bootstrap; customer registration also needs account/profile INSERT access. There is no CLI option to create additional administrators.

```bash
# Configure ADMIN_USERNAME, ADMIN_EMAIL and ADMIN_PASSWORD privately in
# the Passenger environment before first startup; restart after migration.
```

Set these values through Setup Python App environment configuration or the private backend .env. Never publish them in the frontend. The app has no public administrator registration or role-assignment endpoint.

## 5. Restart and verify

Restart the Python app from cPanel. Request the following paths on its actual HTTPS hostname.

| Request | Expected result |
| --- | --- |
| `GET /api/health` | HTTP 200 with `{"status":"ok"}` verifies the worker is serving. |
| `GET /api/books` | HTTP 200 with the active catalog verifies runtime database access. |
| `GET /api/books?search=ዛንታ` | Returns matching active Tigrinya records when that text is present. |
| `GET /docs` and `GET /openapi.json` | Swagger shows the bearer authentication requirement on management operations. |
| `GET /api/admin/books` and each catalog write | Missing credentials yield `401`. A customer token yields `403`. A signed-in admin can retrieve the full inventory and change a disposable staging book. |
| `POST /api/auth/logout` | After logout the same token receives `401` on the admin inventory. |
| Browser requests from each configured frontend | The customer origin can read the public catalog. The dashboard can also complete a preflight using the Authorization header and make authenticated writes. |

Promote the tested code, dependencies and migration revisions together. Record the release and database revision. For rollback, check which application versions can read the current schema. Test the reviewed downgrade on a restored copy first. The baseline refuses to drop a populated catalog and leaves its revision intact.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| Import or dependency installation fails | Confirm Python 3.12, wheel support, the application root, the startup file, and the presence of the migration files. Check the private Passenger log. |
| Startup reports invalid configuration | Verify the PostgreSQL URL syntax and the JSON origin list in the panel. |
| Health is 200 and books returns 503 | Verify connectivity, grants, schema search path, and the installed revision. The private log includes the exception class and SQLSTATE when available. |
| The database connects but an upgrade fails | Run the release under the object owner. Verify the starting revision and any existing unversioned table. |
| Management returns 401 or 403 | For `401`, sign in and check that Passenger receives the Authorization header. For `403`, verify the account's current application role. |
| The dashboard's cross-origin request fails | Check that its exact HTTPS origin is in `ADMIN_CORS_ORIGINS` and restart Passenger after a settings change. |

## Storefront release settings

The customer frontend is a Vite build. Set `VITE_API_BASE_URL` to the API's
public origin when it is separate from the storefront origin, then rebuild.
Set `VITE_STORE_CONTACT_EMAIL`, `VITE_STORE_CONTACT_PHONE`,
`VITE_STORE_WHATSAPP_NUMBER`, `VITE_STORE_INSTAGRAM_URL`,
`VITE_STORE_FACEBOOK_URL`, and `VITE_STORE_TELEGRAM_URL` only to verified store
destinations. Blank values stay unpublished. These values are public build-time
configuration and must never contain credentials.

Configure SMTP with `SMTP_HOST`, `SMTP_PORT`, `SMTP_SECURITY`,
`SMTP_FROM_EMAIL`, and the provider-required username/password. Set a private
`RESET_CODE_SECRET`. Run the verification and recovery outbox CLI commands with
the same app environment on a scheduled cPanel job:

```bash
python -m flask --app wsgi:application send-pending-verifications --limit 100
python -m flask --app wsgi:application send-pending-resets --limit 100
```

No online payment integration is active. The MTN/Airtel merchant product
contracts and credentials, and the proposed Pesapal account/callback setup, are
not present. Details and official documentation links are in
[`PAYMENT_INTEGRATIONS.md`](PAYMENT_INTEGRATIONS.md). The local configured
database also has no eligible UGX or USD delivery pricing; physical checkout
needs operator-supplied provider fees before launch. Do not enable launch traffic
until those settings and all owner-approved translations have been reviewed.
# Newsletter deployment notes

The newsletter schema is Alembic revision `0014_newsletter_subscriptions`.
Upgrade with the existing controlled release process before deploying code.
No newsletter table or data is removed by this revision.

Set `NEWSLETTER_TOKEN_SECRET` to an independently generated random value (at
least 32 characters) and `STOREFRONT_BASE_URL` to the deployed HTTPS storefront
origin. Configure the existing `SMTP_*` variables for the mailbox that sends
the confirmation message. Use the same environment in Passenger and the
scheduled mail command. Schedule `flask send-pending-newsletter-confirmations`
with a modest interval to retry failures; failed sends remain pending and use
bounded exponential retry. Do not expose SMTP or token-secret values in Vite
variables.

Visitors confirm by email before joining. Unsubscribe links are public and do
not require login. The admin dashboard section lists/searches statuses and
exports only confirmed subscribers. Verify actual SMTP delivery and link
behavior against the production domain before announcing the feature.

