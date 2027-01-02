"""Application factory for the Meadi Store bookstore API."""

from typing import Literal
from pathlib import Path

import click
from alembic.util import CommandError
from apiflask import APIFlask, HTTPError
from pydantic import BaseModel
from sqlalchemy import Engine
from sqlalchemy.exc import DBAPIError, TimeoutError as PoolTimeout

from app.api.auth import auth_bp, send_pending_verifications_command
from app.api.books import admin_bp, books_bp
from app.api.customers import customers_bp
from app.api.customer_account import customer_account_bp
from app.api.dashboard import dashboard_bp
from app.api.deliveries import deliveries_bp
from app.api.inventory import inventory_bp
from app.api.newsletter import (newsletter_admin_bp, newsletter_bp,
                                send_pending_newsletter_confirmations_command)
from app.api.orders import orders_bp
from app.api.payments import payments_bp
from app.api.recovery import send_pending_resets_command
from app.api.uploads import covers_bp, uploads_bp
from app.core.auth import create_user_command, ensure_admin_account, set_user_email_command
from app.core.config import Settings
from app.core.cors import init_cors
from app.core.database import init_database
from app.core.database import get_session
from app.services.image_service import CoverAssociationError, ImageValidationError
from app.services.legacy_covers import import_legacy_covers


class Health(BaseModel):
    status: Literal["ok"]


def create_app(settings: Settings | None = None, *, engine: Engine | None = None) -> APIFlask:
    settings = settings if settings is not None else Settings()
    app = APIFlask(__name__, title="Meadi Store API", version="0.1.0", spec_path="/openapi.json")
    app.json.ensure_ascii = False
    app.config["HTTP_ERROR_SCHEMA"] = {
        "type": "object", "required": ["detail"], "properties": {"detail": {"type": "string"}}
    }
    app.config["VALIDATION_ERROR_SCHEMA"] = {
        "type": "object", "required": ["detail"], "properties": {"detail": {"type": "object"}}
    }
    if settings.app_env == "production":
        app.debug = False
    app.extensions["meadi_settings"] = settings
    init_cors(app, settings)
    init_database(app, settings, engine=engine)
    with app.app_context():
        try:
            # Provision the single configured administrator on first startup;
            # later starts preserve the existing account and password.
            ensure_admin_account(settings)
        except (DBAPIError, PoolTimeout, CommandError) as error:
            # Mirror the development schema bootstrap: log and keep serving.
            # The operator restarts once the database is reachable.
            app.logger.warning(
                "Administrator provisioning deferred (%s).", type(error).__name__
            )
    app.cli.add_command(create_user_command)
    app.cli.add_command(set_user_email_command)
    app.cli.add_command(send_pending_resets_command)
    app.cli.add_command(send_pending_verifications_command)
    app.cli.add_command(send_pending_newsletter_confirmations_command)

    @app.cli.command("migrate-book-covers")
    @click.option("--directory", type=click.Path(path_type=Path), default=None)
    def migrate_book_covers_command(directory):
        """Copy legacy cover files into PostgreSQL without deleting them."""
        try:
            count = import_legacy_covers(get_session(), directory or settings.book_cover_dir)
        except (CoverAssociationError, ImageValidationError, OSError, DBAPIError) as error:
            app.logger.error("Legacy book-cover import failed (%s).", type(error).__name__)
            raise click.ClickException("Could not import legacy covers; files were left untouched.") from None
        click.echo(f"Imported {count} legacy book covers. Original files were retained.")
    app.register_blueprint(books_bp, url_prefix="/api")
    app.register_blueprint(admin_bp, url_prefix="/api")
    app.register_blueprint(inventory_bp, url_prefix="/api")
    app.register_blueprint(customers_bp, url_prefix="/api")
    app.register_blueprint(customer_account_bp, url_prefix="/api")
    app.register_blueprint(dashboard_bp, url_prefix="/api")
    app.register_blueprint(deliveries_bp, url_prefix="/api")
    app.register_blueprint(orders_bp, url_prefix="/api")
    app.register_blueprint(payments_bp, url_prefix="/api")
    app.register_blueprint(newsletter_bp, url_prefix="/api")
    app.register_blueprint(newsletter_admin_bp, url_prefix="/api")
    app.register_blueprint(auth_bp, url_prefix="/api/auth")
    app.register_blueprint(uploads_bp, url_prefix="/api")
    app.register_blueprint(covers_bp)

    @app.get("/api/health")
    @app.output(Health)
    def health():
        """Check whether the API process is serving requests."""
        return {"status": "ok"}

    @app.error_processor
    def handle_error(error: HTTPError):
        return {"detail": error.detail or error.message}, error.status_code, error.headers

    return app
