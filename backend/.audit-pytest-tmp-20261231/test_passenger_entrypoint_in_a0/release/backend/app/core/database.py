from threading import Lock

import click
from alembic.util import CommandError
from apiflask import APIFlask
from flask import current_app, g
from sqlalchemy import Engine, make_url
from sqlalchemy.exc import DBAPIError, InterfaceError, OperationalError, SQLAlchemyError
from sqlalchemy.exc import TimeoutError as PoolTimeout
from sqlmodel import Session, create_engine

from app.core.config import Settings
from app.core.migrations import upgrade_database


DATABASE_HELP = "The book database is temporarily unavailable. Please try again later."


def _log_database_error(app: APIFlask, error: Exception) -> None:
    # Driver messages can contain credentials, SQL, or submitted book data.
    sqlstate = getattr(getattr(error, "orig", None), "sqlstate", None)
    app.logger.warning("Book database error (%s, SQLSTATE %s).", type(error).__name__, sqlstate or "unknown")


def create_database_engine(settings: Settings) -> Engine:
    url = make_url(settings.database_url)
    defaults = {"connect_timeout": "10"}
    if settings.app_env == "production":
        defaults["options"] = "-c statement_timeout=30000"
    return create_engine(
        url.set(query={**defaults, **url.query}),
        connect_args={"client_encoding": "UTF8"},
        pool_pre_ping=True,
        pool_recycle=280,
        hide_parameters=True,
    )


def init_database(app: APIFlask, settings: Settings, engine: Engine | None = None) -> None:
    if engine is None:
        engine = create_database_engine(settings)

    needs_schema = settings.app_env == "development"
    schema_lock = Lock()

    def ensure_development_schema() -> None:
        nonlocal needs_schema
        if needs_schema:
            with schema_lock:
                if needs_schema:
                    upgrade_database(engine)
                    needs_schema = False

    def new_session() -> Session:
        ensure_development_schema()
        return Session(engine)

    app.extensions["book_session_factory"] = new_session

    try:
        ensure_development_schema()
    except (DBAPIError, PoolTimeout, CommandError) as error:
        # Keep the health route available. A later catalog request retries setup.
        _log_database_error(app, error)

    @app.cli.command("init-db")
    def init_db_command() -> None:
        """Upgrade the configured catalog database to the latest migration."""
        try:
            upgrade_database(engine)
        except (SQLAlchemyError, CommandError) as error:
            _log_database_error(app, error)
            raise click.ClickException("Could not initialize the book database.") from None
        click.echo("Book database initialized.")

    @app.errorhandler(DBAPIError)
    @app.errorhandler(PoolTimeout)
    @app.errorhandler(CommandError)
    def handle_database_error(error: Exception):
        _log_database_error(app, error)
        if isinstance(error, (OperationalError, InterfaceError, PoolTimeout, CommandError)):
            return {"detail": DATABASE_HELP}, 503
        # Undefined table/column, unknown schema, or insufficient privileges.
        if error.connection_invalidated or getattr(error.orig, "sqlstate", None) in {
            "42P01", "42703", "3F000", "42501"
        }:
            return {"detail": DATABASE_HELP}, 503
        return {"detail": "The database request could not be completed."}, 500

    @app.teardown_appcontext
    def close_session(_error: BaseException | None) -> None:
        session = g.pop("book_session", None)
        if session is not None:
            try:
                # close() also rolls back any transaction left open by the request.
                session.close()
            except SQLAlchemyError as error:
                _log_database_error(app, error)


def get_session() -> Session:
    if "book_session" not in g:
        g.book_session = current_app.extensions["book_session_factory"]()
    return g.book_session
