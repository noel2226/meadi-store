"""Application factory for the Meadi Store bookstore API."""

from typing import Literal

from apiflask import APIFlask, HTTPError
from pydantic import BaseModel
from sqlalchemy import Engine

from app.api.auth import auth_bp
from app.api.books import admin_bp, books_bp
from app.api.recovery import send_pending_resets_command
from app.core.auth import create_user_command, set_user_email_command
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
    init_cors(app, settings)
    init_database(app, settings, engine=engine)
    app.cli.add_command(create_user_command)
    app.cli.add_command(set_user_email_command)
    app.cli.add_command(send_pending_resets_command)
    app.register_blueprint(books_bp, url_prefix="/api")
    app.register_blueprint(admin_bp, url_prefix="/api")
    app.register_blueprint(auth_bp, url_prefix="/api/auth")

    @app.get("/api/health")
    @app.output(Health)
    def health():
        """Check whether the API process is serving requests."""
        return {"status": "ok"}

    @app.error_processor
    def handle_error(error: HTTPError):
        return {"detail": error.detail or error.message}, error.status_code, error.headers

    return app
