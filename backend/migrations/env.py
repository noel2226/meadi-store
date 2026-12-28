"""Alembic CLI and application migrations share settings, metadata, and locking."""

import logging

from alembic import context
from alembic.util import CommandError
from sqlalchemy import Connection
from sqlalchemy.exc import OperationalError
from sqlmodel import SQLModel

import app.models  # Register table models before comparing metadata.
from app.core.config import Settings
from app.core.database import create_database_engine


if context.config.cmd_opts is not None:
    # Keep CLI progress on stderr so offline SQL remains executable.
    logging.basicConfig(format="%(levelname)s [%(name)s] %(message)s")
    logging.getLogger("alembic").setLevel(logging.INFO)


def include_object(obj, name, type_, reflected, compare_to):
    # Shared databases can contain other apps' tables. Never propose dropping them.
    return not (type_ == "table" and reflected and compare_to is None)


def run_online(connection: Connection) -> None:
    with connection.begin():
        if connection.dialect.name == "postgresql":
            # Serialize revision checks and DDL across workers and release commands.
            connection.exec_driver_sql("SELECT pg_advisory_xact_lock(169882913, 1)")
        context.configure(
            connection=connection, target_metadata=SQLModel.metadata,
            compare_type=True, include_object=include_object,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    # Compiling a release SQL script requires only the PostgreSQL dialect.
    context.configure(
        dialect_name="postgresql", target_metadata=SQLModel.metadata,
        literal_binds=True, include_object=include_object,
    )
    with context.begin_transaction():
        context.execute("SELECT pg_advisory_xact_lock(169882913, 1)")
        context.run_migrations()
elif context.config.attributes.get("connection") is not None:
    run_online(context.config.attributes["connection"])
else:
    engine = create_database_engine(Settings())
    try:
        with engine.connect() as connection:
            run_online(connection)
    except OperationalError as error:
        state = getattr(error.orig, "sqlstate", None) or "unavailable"
        raise CommandError(
            f"PostgreSQL operation failed (SQLSTATE {state}). Check connectivity, privileges and server logs."
        ) from None
    finally:
        engine.dispose()
