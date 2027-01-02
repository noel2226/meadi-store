import click
from apiflask import APIBlueprint, abort
from flask import current_app, g, request
from flask.cli import with_appcontext
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from sqlalchemy.exc import SQLAlchemyError

from app.api.recovery import recovery_bp
from app.core.rate_limits import consume_auth_quota
from app.schemas.customer import Name, Phone
from app.core.verification import confirm_email_verification, request_email_verification, send_pending_verifications
from app.core.auth import (
    CSRF_COOKIE_NAME, MAX_PASSWORD_LENGTH, SESSION_COOKIE_NAME, SESSION_LIFETIME,
    AccountEmail, CustomerPassword, bearer_auth, create_account, issue_csrf_token,
    issue_token, revoke_session,
)


auth_bp = APIBlueprint("auth", __name__, tag="Authentication")
auth_bp.register_blueprint(recovery_bp, url_prefix="/password-reset")


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    email: AccountEmail
    password: SecretStr = Field(min_length=1, max_length=MAX_PASSWORD_LENGTH)


class RegisterRequest(LoginRequest):
    password: CustomerPassword
    first_name: Name | None = None
    last_name: Name | None = None
    phone: Phone | None = None


class RegistrationResponse(BaseModel):
    message: str
    verification_available: bool = False


class SessionResponse(BaseModel):
    expires_in: int


@auth_bp.before_request
def limit_auth_body():
    request.max_content_length = 4096
    if request.method != "POST":
        return
    scope = {"auth.login": "login", "auth.register": "registration"}.get(request.endpoint)
    if scope is None:
        return
    settings = current_app.extensions["meadi_settings"]
    retry = consume_auth_quota(
        scope, request.remote_addr or "unknown",
        getattr(settings, f"auth_{scope}_limit"),
        getattr(settings, f"auth_{scope}_window_seconds"),
    )
    if retry:
        abort(429, "Too many attempts. Please try again later.", headers={"Retry-After": str(retry)})


def session_cookie_parameters() -> dict:
    """Shared attributes for setting and clearing the session cookie.

    Secure is enabled only in production so the HttpOnly cookie can be set
    over plain HTTP during local development. No Domain attribute is set, so
    the cookie is host-only.
    """
    settings = current_app.extensions["meadi_settings"]
    return {
        "path": "/",
        "secure": settings.app_env == "production",
        "httponly": True,
        "samesite": "Strict",
    }


def csrf_cookie_parameters() -> dict:
    """Session cookie attributes with HttpOnly disabled.

    The CSRF token must be readable by the frontend's JavaScript, which
    echoes it back in the X-CSRF-Token request header.
    """
    parameters = session_cookie_parameters()
    parameters["httponly"] = False
    return parameters


@auth_bp.after_request
def prevent_auth_caching(response):
    response.headers["Cache-Control"] = "no-store"
    return response


@auth_bp.after_request
def manage_session_cookie(response):
    """Set the session and CSRF cookies on login, clear both on logout."""
    if request.endpoint == "auth.login" and response.status_code == 200:
        token = getattr(g, "session_token", None)
        csrf_token = getattr(g, "csrf_token", None)
        if token and csrf_token:
            max_age = int(SESSION_LIFETIME.total_seconds())
            response.set_cookie(
                SESSION_COOKIE_NAME, token,
                max_age=max_age, **session_cookie_parameters(),
            )
            response.set_cookie(
                CSRF_COOKIE_NAME, csrf_token,
                max_age=max_age, **csrf_cookie_parameters(),
            )
    elif request.endpoint == "auth.logout" and response.status_code == 204:
        response.delete_cookie(SESSION_COOKIE_NAME, **session_cookie_parameters())
        response.delete_cookie(CSRF_COOKIE_NAME, **csrf_cookie_parameters())
    return response


@auth_bp.post("/login")
@auth_bp.input(LoginRequest)
@auth_bp.output(SessionResponse)
@auth_bp.doc(responses=[401, 429])
def login(json_data: LoginRequest):
    """Authenticate using an HttpOnly session cookie."""
    token = issue_token(json_data.email, json_data.password.get_secret_value())
    if token is None:
        abort(401, "Invalid email or password.")
    # The cookies are set by the manage_session_cookie after_request handler,
    # which reads both tokens from the request-scoped application context.
    g.session_token = token
    g.csrf_token = issue_csrf_token(token)
    return SessionResponse(expires_in=int(SESSION_LIFETIME.total_seconds()))


@auth_bp.post("/register")
@auth_bp.input(RegisterRequest)
@auth_bp.output(RegistrationResponse, status_code=202)
@auth_bp.doc(responses=[429])
def register(json_data: RegisterRequest):
    """Register a customer. Existing accounts receive the same acknowledgement."""
    available = current_app.extensions["meadi_settings"].recovery_configured
    created = create_account(json_data.email, json_data.password.get_secret_value(), role="customer",
                             first_name=json_data.first_name, last_name=json_data.last_name,
                             phone=json_data.phone)
    if created and available:
        request_email_verification(json_data.email, request.remote_addr or "unknown")
    return RegistrationResponse(message="Registration request received.", verification_available=available)


class VerificationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: AccountEmail


class VerificationConfirmation(VerificationRequest):
    code: SecretStr = Field(min_length=1, max_length=128)


@auth_bp.post("/verify-email/request")
@auth_bp.input(VerificationRequest)
@auth_bp.output(RegistrationResponse, status_code=202)
def resend_verification(json_data: VerificationRequest):
    if not current_app.extensions["meadi_settings"].recovery_configured:
        abort(503, "Email verification is temporarily unavailable.")
    request_email_verification(json_data.email, request.remote_addr or "unknown")
    return RegistrationResponse(message="If eligible, a verification email will be sent.", verification_available=True)


@auth_bp.post("/verify-email/confirm")
@auth_bp.input(VerificationConfirmation)
@auth_bp.output({}, status_code=204)
def verify_email(json_data: VerificationConfirmation):
    if not confirm_email_verification(json_data.email, json_data.code.get_secret_value()):
        abort(400, "The verification code is invalid or expired.")
    return {}


@click.command("send-pending-verifications")
@click.option("--limit", type=click.IntRange(1, 500), default=50, show_default=True)
@with_appcontext
def send_pending_verifications_command(limit: int):
    if not current_app.extensions["meadi_settings"].recovery_configured:
        raise click.ClickException("Configure SMTP and RESET_CODE_SECRET before sending verification emails.")
    try:
        delivered, failed = send_pending_verifications(limit)
    except SQLAlchemyError:
        raise click.ClickException("Could not process verification requests.") from None
    if failed:
        raise click.ClickException(f"Delivered {delivered} verification emails. {failed} deliveries failed.")
    click.echo(f"Delivered {delivered} verification emails.")


@auth_bp.post("/logout")
@auth_bp.auth_required(bearer_auth)
@auth_bp.output({}, status_code=204)
def logout():
    """End the current bearer session."""
    revoke_session(bearer_auth.current_user)
    return {}


@auth_bp.get("/session")
@auth_bp.auth_required(bearer_auth, roles=["admin"])
@auth_bp.output({}, status_code=204)
@auth_bp.doc(responses=[401, 403])
def session_status():
    """Report whether the current session belongs to an administrator."""
    return {}
