import click
from apiflask import APIBlueprint, abort
from flask import current_app, request
from flask.cli import with_appcontext
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from sqlalchemy.exc import SQLAlchemyError

from app.core.auth import AccountEmail, CustomerPassword
from app.core.recovery import confirm_password_reset, request_password_reset, send_pending_resets


recovery_bp = APIBlueprint("recovery", __name__, tag="Authentication")


class ResetRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    email: AccountEmail


class ResetConfirmation(ResetRequest):
    code: SecretStr = Field(min_length=1, max_length=128)
    new_password: CustomerPassword


class ResetAcknowledgement(BaseModel):
    message: str


@recovery_bp.before_request
def check_recovery_configuration():
    if request.method == "POST" and not current_app.extensions["meadi_settings"].recovery_configured:
        abort(503, "Password recovery is temporarily unavailable.")


@recovery_bp.post("/request")
@recovery_bp.input(ResetRequest)
@recovery_bp.output(ResetAcknowledgement, status_code=202)
def request_reset(json_data: ResetRequest):
    """Request a password reset code by email."""
    # Use the peer supplied by the WSGI server, never a client-supplied forwarding header.
    request_password_reset(json_data.email, request.remote_addr or "unknown")
    return {"message": "If the account is eligible, a password reset code will be sent."}


@recovery_bp.post("/confirm")
@recovery_bp.input(ResetConfirmation)
@recovery_bp.output({}, status_code=204)
@recovery_bp.doc(responses=[400, 503])
def confirm_reset(json_data: ResetConfirmation):
    """Use an emailed code to set a new password and end every existing session."""
    if not confirm_password_reset(
        json_data.email, json_data.code.get_secret_value(),
        json_data.new_password.get_secret_value(), request.remote_addr or "unknown",
    ):
        abort(400, "The password reset code is invalid or expired.")
    return {}


@click.command("send-pending-resets")
@click.option("--limit", type=click.IntRange(1, 500), default=50, show_default=True)
@with_appcontext
def send_pending_resets_command(limit: int):
    """Deliver a bounded batch of queued password reset emails."""
    if not current_app.extensions["meadi_settings"].recovery_configured:
        raise click.ClickException("Configure SMTP and RESET_CODE_SECRET before sending password reset emails.")
    try:
        delivered, failed = send_pending_resets(limit=limit)
    except SQLAlchemyError:
        raise click.ClickException("Could not process password reset requests. Check database access and migrations.") from None
    if failed:
        raise click.ClickException(f"Delivered {delivered} password reset emails. {failed} deliveries failed.")
    if delivered:
        click.echo(f"Delivered {delivered} password reset emails.")
