"""Application factory for the Meadi Store bookstore API."""

from typing import Literal

from alembic.util import CommandError
from apiflask import APIFlask, HTTPError
from pydantic import BaseModel
from sqlalchemy import Engine
from sqlalchemy.exc import DBAPIError, TimeoutError as PoolTimeout

from app.api.auth import auth_bp
from app.api.books import admin_bp, books_bp
from app.api.recovery import send_pending_resets_command
from app.api.uploads import covers_bp, uploads_bp
from app.core.auth import create_user_command, ensure_admin_account, set_user_email_command
from app.core.config import Settings
from app.core.cors import init_cors
from app.core.database import init_database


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
    app.config["BOOK_COVER_DIR"] = settings.book_cover_dir.resolve()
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
    app.register_blueprint(books_bp, url_prefix="/api")
    app.register_blueprint(admin_bp, url_prefix="/api")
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
