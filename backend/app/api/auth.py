from typing import Literal

from apiflask import APIBlueprint, abort
from flask import current_app, g, request
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from app.api.recovery import recovery_bp
from app.core.auth import (
    CSRF_COOKIE_NAME, MAX_PASSWORD_LENGTH, SESSION_COOKIE_NAME, SESSION_LIFETIME,
    AccountEmail, NewPassword, bearer_auth, create_account, issue_csrf_token,
    issue_token, revoke_session,
)


auth_bp = APIBlueprint("auth", __name__, tag="Authentication")
auth_bp.register_blueprint(recovery_bp, url_prefix="/password-reset")


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    email: AccountEmail
    password: SecretStr = Field(min_length=1, max_length=MAX_PASSWORD_LENGTH)


class RegisterRequest(LoginRequest):
    password: NewPassword


class RegistrationResponse(BaseModel):
    message: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["Bearer"]
    expires_in: int


@auth_bp.before_request
def limit_auth_body():
    request.max_content_length = 4096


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
@auth_bp.output(TokenResponse)
@auth_bp.doc(responses=[401])
def login(json_data: LoginRequest):
    """Exchange account credentials for a temporary bearer token."""
    token = issue_token(json_data.email, json_data.password.get_secret_value())
    if token is None:
        abort(401, "Invalid email or password.")
    # The cookies are set by the manage_session_cookie after_request handler,
    # which reads both tokens from the request-scoped application context.
    g.session_token = token
    g.csrf_token = issue_csrf_token(token)
    return TokenResponse(access_token=token, token_type="Bearer", expires_in=int(SESSION_LIFETIME.total_seconds()))


@auth_bp.post("/register")
@auth_bp.input(RegisterRequest)
@auth_bp.output(RegistrationResponse, status_code=202)
def register(json_data: RegisterRequest):
    """Register a customer. Existing accounts receive the same acknowledgement."""
    create_account(json_data.email, json_data.password.get_secret_value(), role="customer")
    return RegistrationResponse(message="Registration request received.")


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
