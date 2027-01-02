# Security release requirements

## Authentication changes

Login sets the HttpOnly session cookie and readable session-bound CSRF cookie.
Its JSON response contains only `expires_in`; it never contains the session
token. Both existing React login flows already ignore the login response body.
Existing bearer sessions remain accepted until expiry or revocation. External
clients that previously read `access_token` must adopt cookie sessions and CSRF
headers before this release. Do not copy session cookies into browser storage.

Authentication quotas use the existing `reset_rate_limit` table. No schema
change is required for this release. The application database role needs
`SELECT`, `INSERT`, `UPDATE`, and `DELETE` on this table. Each source has separate
login and registration counters, shared by all Passenger processes. Expired
counters are removed during authentication requests. No account is deleted.

The defaults are 10 login requests per 900 seconds and 5 registrations per
3600 seconds, including invalid submissions. All accounts, including unknown
emails, consume the same quota. Exhausted requests return HTTP 429 and
`Retry-After` before password hashing. Configure these positive integer settings
privately in the process environment if operational needs require adjustment:

```text
AUTH_LOGIN_LIMIT=10
AUTH_LOGIN_WINDOW_SECONDS=900
AUTH_REGISTRATION_LIMIT=5
AUTH_REGISTRATION_WINDOW_SECONDS=3600
```

The existing five-failure account lockout is retained. Source quotas reduce
abuse, but distributed attackers can still trigger account lockouts; monitor
repeated lockouts and add provider/WAF limits if needed. Shared networks also
share a quota, so review real traffic before changing limits.

The source is WSGI `REMOTE_ADDR`. The app does not trust `X-Forwarded-For`.
Confirm with TrueHost that Passenger receives the actual client address. If
every request appears to come from a proxy, resolve trusted proxy handling
with the provider before public launch. Never accept arbitrary forwarded
headers from the internet or add unrestricted ProxyFix middleware.

## Mail diagnostics

Mail transport failures log only the stage (`tls_context`, `connect`,
`starttls`, `authenticate`, `transmit`, or `close`), exception class, and numeric
SMTP status code when available. Missing SMTP host/sender and partial
credentials produce separate configuration messages. The original exception
is retained as the internal cause; do not log its raw text or traceback,
which can contain addresses, tokens, or credentials. Public errors stay generic.

Existing verification/recovery/newsletter retry and lease behavior is retained.
Newsletter failures do not confirm subscribers. Automatic newsletter retries
stop after five failed attempts; investigate the diagnostic stage before
using the existing administrator retry action.

## Staging before public traffic

1. Use a separate staging database and disposable accounts. Do not run tests
   against production. Verify the current Alembic head using the existing
   controlled release process; application startup does not migrate production.
2. Keep the Python application root, source, `.env`, and logs outside
   `public_html`. Publish only the frontend build to the static document root.
   Use Python 3.12 and the existing Passenger WSGI callable. Disable debug.
3. Configure the actual HTTPS origins in `CORS_ORIGINS` and
   `ADMIN_CORS_ORIGINS`. Keep cookie/CSRF settings enabled. Prefer a same-origin
   browser API deployment; verify cookie delivery and CSRF cookie readability
   with the actual domain topology. Different sites are incompatible with
   Strict cookies without further architecture work. Do not weaken cookies
   as a deployment workaround.
4. For a separate API origin set `VITE_API_BASE_URL` to that real HTTPS origin
   before the production Vite build. With no override, production uses the
   frontend's own origin. Vite values are public and must contain no secrets.
5. Obtain the PostgreSQL hostname and TLS requirements from TrueHost. For a
   remote database use the supplied CA and `sslmode=verify-full`; do not guess
   hostnames or certificates. Run the existing `test_db_connection.py` against
   staging. Successful SQLite tests do not establish PostgreSQL connectivity.
6. Set SMTP host, port, security mode, sender and any required credentials
   using the provider's confirmed settings. Configure independent private
   `RESET_CODE_SECRET` and `NEWSLETTER_TOKEN_SECRET` values and an HTTPS
   `STOREFRONT_BASE_URL`. Schedule the existing mail commands using the same
   environment as Passenger. Test delivery to a controlled staging mailbox.
7. Check cookie login/session/logout, missing-CSRF rejection, customer denial
   on admin endpoints, 429/Retry-After behavior, and verification/recovery.
   Confirm password reset and suspension still revoke existing sessions.
8. Monitor unverified registration growth. Agree a retention period with the
   operator and review counts before any cleanup. Do not delete existing
   customers automatically: they may have orders or other associated records.
   Any future cleanup needs explicit eligibility rules and a reviewed dry run.

Keep existing credentials untouched when applying this release. Actual cPanel
paths, client IP forwarding, database TLS and SMTP delivery require validation
in the hosting account before launch.
