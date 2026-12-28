from typing import Literal

from apiflask import APIBlueprint, abort
from flask import request
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from app.api.recovery import recovery_bp
from app.core.auth import (
    MAX_PASSWORD_LENGTH, SESSION_LIFETIME, AccountEmail, NewPassword,
    bearer_auth, create_account, issue_token, revoke_session,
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


@auth_bp.after_request
def prevent_auth_caching(response):
    response.headers["Cache-Control"] = "no-store"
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
