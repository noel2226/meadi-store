# Meadi Store backend walkthrough

This report follows the code from starting a Python process to returning a catalog response. Paths in the tables are relative to `backend/`. The [work and deployment report](DEPLOYMENT_REPORT.md) covers the migration sequence and cPanel setup.

## 1. Choose the entry point

| Action | First module | What it calls |
| --- | --- | --- |
| Local server | Flask CLI imports `app/main.py` | The module sets `app = create_app()`. The CLI serves that Flask object. |
| cPanel Python selector | Loads `wsgi.py` | The loader resolves the backend directory from its own filename, constructs `Settings(app_env="production")` and passes it to `create_app()`. Production startup configuration errors are logged without the connection string. Passenger calls the resulting `application` WSGI object for each request. |
| Conventional Passenger loader | Imports `passenger_wsgi.py` | The loader imports the same `application` from `wsgi.py`. Python's module cache lets both entry points refer to the same object in a process. |
| Tests | The test module imports `app.create_app` | Tests pass explicit settings and a disposable SQLAlchemy engine. Flask's test client can then exercise the same route and service code without a hosting account. |

The operating system starts the Python process. The entry module constructs the app once per worker import. Individual HTTP requests reuse the worker's app and database engine.

## 2. Build the app and register its functions

1. `app/__init__.py:create_app()` uses supplied settings or constructs `app.core.config.Settings()`. Pydantic Settings reads `DATABASE_URL`, `APP_ENV`, `CORS_ORIGINS` and `ADMIN_CORS_ORIGINS`. It locates `backend/.env` relative to the config module. Explicit constructor arguments take precedence over environment variables, which take precedence over the file.
2. `create_app()` constructs an `APIFlask` instance, enables Unicode JSON responses and disables debug in production. The customer origin list grants cross-origin public catalog reads. The admin origin list permits the dashboard's preflight requests with the Authorization header and write methods. In development, these origins default to `http://localhost:3000` and `http://localhost:3001`, respectively. Production defaults to `https://meadistore.com` for the customer site and an empty admin list.
3. `create_app()` calls `app.core.database.init_database(app, settings, engine=...)`. It uses the injected test engine or calls `create_database_engine(settings)`, which creates a Psycopg-backed engine with UTF-8 client encoding, connection liveness checks and a 280-second pool recycle.
4. `init_database()` stores `new_session()` in `app.extensions["book_session_factory"]`. In development, `ensure_development_schema()` calls `app.core.migrations.upgrade_database(engine)` until it succeeds. A catalog request can retry after an outage. Production workers only construct the engine and session factory.
5. The explicit Flask `init-db` command calls the same `upgrade_database()` helper, which supplies a connection to Alembic's `command.upgrade(config, "head")`. The Alembic CLI can also run independently of Flask. Its `migrations/env.py` imports `app.models`, reads `SQLModel.metadata`, and opens its own engine from `Settings()` for online commands. PostgreSQL serializes migration transactions with an advisory lock. Alembic reads the revision from `alembic_version`, invokes the pending revisions in order, and records each successful step.
6. `create_app()` registers the books, admin and authentication blueprints in both modes. Customer requests reach the public views in `app/api/books.py`. The admin blueprint enforces a common bearer credential and admin-role check for the management views. The auth blueprint handles login and logout. The operator's `create-user` command is registered on the Flask CLI.
7. The factory registers the `health()` view and `handle_error()` formatter. Database error handlers and the `close_session()` teardown hook were registered by `init_database()`. The factory returns the app to its entry module.

## 3. Follow one HTTP request

```mermaid
sequenceDiagram
    participant C as Frontend or Swagger UI
    participant W as Flask WSGI app
    participant R as app.api.books
    participant D as app.core.database
    participant S as app.services.books
    participant M as PostgreSQL
    C->>W: GET /api/books?search=ዛንታ
    W->>R: Match route and validate BookQuery
    R->>D: get_session()
    D-->>R: Request-scoped Session
    R->>S: list_books(session, category, search)
    S->>M: session.exec(SELECT with bound parameters)
    M-->>S: Matching book rows
    S-->>R: Sequence of Book objects
    R-->>W: Serialize each book using BookRead
    W-->>C: 200 JSON array and applicable CORS headers
    W->>D: close_session() during context teardown
```

1. The local WSGI server or Passenger calls the Flask application with a WSGI environment and response callback. Flask enters `wsgi_app()`, pushes a request context, and matches the HTTP method and URL. `full_dispatch_request()` runs the applicable before-request hooks and calls `dispatch_request()` to invoke the matched view.
2. APIFlask's input wrapper calls its Pydantic adapter's `validate_input()`. For the list route it reads `request.args` and calls `BookQuery.model_validate()`. It passes that model as `query_data` to `app.api.books.list_books()`.
3. The view calls `get_session()`. On the first call in this request it invokes the stored `new_session()` factory, which returns `Session(engine)`. The session is cached at `flask.g.book_session` for use within that application context.
4. The view calls `app.services.books.list_books()`. It builds `select(Book)`, filters to active records, optionally adds a category predicate and an OR across the two titles and two authors, then calls `session.exec(...).all()`. Search treats `%` and `_` literally. The database returns matching rows ordered by book ID. Only the admin inventory view passes `include_inactive=True`.
5. The view calls `BookRead.model_validate(record)` for each returned book to select the public fields. APIFlask's output wrapper calls its adapter's `serialize_output()`, which calls `model_dump(mode="json", by_alias=True)` on these models. The frontend receives a JSON array. Tigrinya is preserved and monetary values use the API's decimal string representation.
6. Flask finalizes the response with applicable CORS headers. As the request context is released, Flask calls `close_session()`. It removes the session from `g` and calls `Session.close()`, releasing its connection to the pool and ending any unfinished transaction. The engine is shared across requests.

### Follow a dashboard session

1. The operator provisions an account through the Flask `create-user` command. It collects a password through a hidden prompt and inserts an account with a password hash and the chosen application role. Accounts default to `customer`.
2. The dashboard sends `POST /api/auth/login` with a JSON username and password. The auth handler looks up the account, checks its status and verifies the password. Repeated failed attempts on an account temporarily lock sign-in. Successful login creates an `access_session` row associated with the account, storing the digest of a random token and an expiry. The response contains the bearer token and its lifetime in seconds.
3. The dashboard sends `Authorization: Bearer <access_token>` with its management request. APIFlask's token verifier looks up the digest and verifies the session is current and the account is active. The admin blueprint checks the account's current role before the view processes any body or accesses book data. An admin with a valid token can use the same protected routes in development and production.
4. With access granted, `GET /api/admin/books` uses the catalog service to include inactive entries. For a write, APIFlask validates the input when applicable and the view invokes the corresponding catalog service. The same request-scoped database session is available throughout.
5. The dashboard sends `POST /api/auth/logout` with its bearer token. The handler revokes that session in PostgreSQL. Other Passenger workers observe the revocation on the next request. The dashboard discards the token from memory.

## 4. Follow the other routes

In Swagger the shared item URL is labeled `/api/books/{identifier}`. GET interprets the identifier as a slug. PATCH and DELETE use Flask's integer path converter and pass the numeric ID to the service. For example, `GET /api/books/stories-from-home` and `PATCH /api/books/7` can refer to the same row.

| Request | Flask view → service function | Database call and result |
| --- | --- | --- |
| `GET /api/health` | `app.create_app.<locals>.health()` | Returns `{"status":"ok"}` directly. A separate catalog read checks database availability. |
| `GET /api/books/{slug}` | `api.books.get_book(identifier)` → `services.books.active_book_by_slug(session, slug)` | `session.exec(select(...)).one_or_none()` matches an active record. The view returns `BookRead` or calls `abort(404, ...)`. |
| `GET /api/admin/books` | Admin authorization → `services.books.list_books(..., include_inactive=True)` | Lists active and inactive books and accepts the same search and category parameters as the public catalog. |
| `POST /api/books` | Validate `BookCreate` → `api.books.create_book()` → `services.books.create_book(session, payload)` | `Book.model_validate(payload)` creates the table object. `session.add()`, `commit()`, and `refresh()` insert it and load generated fields. Output is `BookRead`, status `201`. |
| `PATCH /api/books/{book_id}` | Validate `BookUpdate` → `api.books.update_book()` → `services.books.update_book(session, id, payload)` | `session.get(Book, id)` finds the row. `payload.model_dump(exclude_unset=True)` selects only supplied fields. `book.sqlmodel_update()`, `commit()`, and `refresh()` persist and return the changes. Missing ID gives `404`. |
| `DELETE /api/books/{book_id}` | `api.books.delete_book()` → `services.books.delete_book(session, id)` | `session.get()`, `delete()`, and `commit()` remove the row. The service returns a boolean, which the view maps to an empty `204` response or `404`. |
| `GET /docs` and `GET /openapi.json` | APIFlask's documentation and specification handlers | Swagger UI uses OpenAPI metadata for the registered views, parameters and schemas. These requests need no catalog session. |

**Example write failure.** Two creates can request the same slug. PostgreSQL enforces the unique constraint at commit. The create service catches `IntegrityError`, calls `session.rollback()`, and checks for the existing slug. A confirmed duplicate raises `DuplicateSlugError`. The view catches it and calls `abort(409, ...)`. The shared HTTP error formatter returns a JSON `detail` field.

## 5. Know which module owns a change

| Module | Responsibility |
| --- | --- |
| `app/core/config.py` | Environment loading, deployment mode and browser-origin allowlist. |
| `app/api/auth.py`, `app/core/auth.py` | Login and logout routes, bearer verification, account roles, session issuance and operator provisioning. |
| `app/models/identity.py` | Account credentials and roles, login-throttling state and expiring server-side sessions. |
| `app/core/database.py` | Engine, connection pool, per-request sessions, schema setup, CLI initialization, sanitized database error logging, teardown. |
| `app/models/book.py` | Bilingual table fields, types and validation. The existing description limit remains 65,535 UTF-8 bytes per language. |
| `app/models/__init__.py` | Imports each persistent table model so it registers with SQLModel. Add future table model imports here. |
| `app/core/migrations.py`, `migrations/` | Shared migration entry point, Alembic environment, revision template and reviewed upgrade/downgrade scripts. |
| `app/schemas/book.py` | `BookQuery` for filters, `BookCreate` for inserts, `BookUpdate` for editable fields and `BookRead` for responses. Omitted patch fields are distinguishable from supplied values such as zero or false. |
| `app/services/books.py` | Catalog predicates and transactions, independent of HTTP. The service accepts an existing session. |
| `app/api/books.py` | URL rules, request/response schemas, calls to the session factory and services, mapping missing records and duplicates to HTTP errors. |
| `app/__init__.py` | Wires configuration, database, blueprints, CORS, health and HTTP error formatting into the app. |

There is one `book` table. Its numeric primary key is used for mutations and its unique slug identifies a public details page. English and Tigrinya fields share a row, as do the two prices. The table holds format, optional pages, category, stock, optional cover URL, active status and creation time. Public queries filter on active status; setting `is_active=false` hides the book while keeping the row.

## 6. See what the client receives on failure

- Missing or invalid credentials give `401` on admin operations. An authenticated customer receives `403`. Authorization runs before catalog validation or mutation.
- For an authorized book write, an unsupported request content type gives `415`. Malformed JSON gives `400`. A well-formed body with invalid fields produces `422`, with messages indexed by location and field under `detail`.
- A missing public book produces `404`. An unsupported method on the public collection produces `405`.
- A connection failure reaches `handle_database_error()`, which logs the exception type and PostgreSQL SQLSTATE when available and returns `503` with a short message.
- Teardown also runs after a failed request. A later request obtains a new session and can recover when PostgreSQL becomes available.

Both frontends use the same API URL. Only the backend and the provisioning tools receive database credentials. The customer app can browse anonymously, and the dashboard authenticates each protected request using its operator's bearer session.
