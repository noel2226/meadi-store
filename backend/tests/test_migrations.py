import os
import subprocess
import sys
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from alembic.util import CommandError
from sqlalchemy import inspect, text
from sqlalchemy.exc import SQLAlchemyError

from app.core.migrations import upgrade_database


def run_cli(backend, database_url, *args):
    return subprocess.run(
        [sys.executable, *args], cwd=backend,
        env=os.environ | {"DATABASE_URL": database_url, "APP_ENV": "production"},
        text=True, capture_output=True, timeout=30,
    )


def test_preserve_preexisting_unversioned_catalog(engine):
    with engine.begin() as conn:
        conn.exec_driver_sql("CREATE TABLE book (id INTEGER PRIMARY KEY)")
        conn.exec_driver_sql("INSERT INTO book VALUES (123)")
    with pytest.raises(CommandError, match="already exists"):
        upgrade_database(engine)
    with engine.connect() as conn:
        assert conn.exec_driver_sql("SELECT id FROM book").scalar_one() == 123


def test_inventory_upgrade_preserves_existing_stock_and_history(engine):
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    with engine.connect() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "0004_email_verification")

    with engine.begin() as connection:
        connection.execute(text("""
            INSERT INTO book (slug, title_en, title_ti, author_en, author_ti,
                description_en, description_ti, book_format, category, price_ugx,
                price_usd, stock_quantity, is_active, created_at)
            VALUES (:slug, :title_en, :title_ti, :author_en, :author_ti,
                :description_en, :description_ti, 'physical', 'poetry', 18000,
                5.00, 7, true, CURRENT_TIMESTAMP)
        """), {
            "slug": "legacy-stock", "title_en": "Old Book", "title_ti": "መጽሓፍ",
            "author_en": "Author", "author_ti": "ደራሲ",
            "description_en": "Description", "description_ti": "መግለጺ",
        })

    upgrade_database(engine)
    with engine.connect() as connection:
        stock, threshold = connection.exec_driver_sql(
            "SELECT stock_quantity, low_stock_threshold FROM book WHERE slug = 'legacy-stock'"
        ).one()
        assert (stock, threshold) == (7, 5)
        baseline = connection.exec_driver_sql("""
            SELECT previous_quantity, change_quantity, new_quantity, movement_type,
                   reason, admin_id FROM stock_movement
        """).one()
        assert baseline == (0, 7, 7, "initial", "Inventory baseline", None)

    with engine.connect() as connection:
        config.attributes["connection"] = connection
        with pytest.raises((CommandError, SQLAlchemyError), match="history contains data"):
            command.downgrade(config, "0004_email_verification")
    with engine.connect() as connection:
        assert connection.exec_driver_sql("SELECT stock_quantity FROM book").scalar_one() == 7
        assert connection.exec_driver_sql("SELECT count(*) FROM stock_movement").scalar_one() == 1


def test_offline_release_sql_and_failure_redaction(staged_backend):
    marker = "private-test-password"
    invalid_url = f"invalid://user:{marker}@localhost/unused"
    sql = run_cli(staged_backend, invalid_url, "-m", "alembic", "upgrade", "base:head", "--sql")
    assert sql.returncode == 0, sql.stderr
    assert all(part in sql.stdout for part in ("BEGIN;", "CREATE TABLE book", "alembic_version", "COMMIT;"))
    assert marker not in sql.stdout + sql.stderr
    probe = run_cli(staged_backend, invalid_url, "test_db_connection.py")
    assert probe.returncode == 1 and "FAIL" in probe.stderr
    assert marker not in probe.stdout + probe.stderr


def test_postgresql_revision_lifecycle(engine, staged_backend):
    if engine.dialect.name != "postgresql":
        pytest.skip("requires --postgres")
    url = engine.url.render_as_string(hide_password=False)

    def alembic(*args):
        result = run_cli(staged_backend, url, "-m", "alembic", *args)
        assert result.returncode == 0, result.stderr + result.stdout
        return result.stdout

    probe = run_cli(staged_backend, url, "test_db_connection.py")
    assert probe.returncode == 0 and "SELECT 1 returned 1" in probe.stdout
    assert not inspect(engine).has_table("book")
    # Apply the same offline SQL a release operator can use from cPanel.
    release_sql = alembic("upgrade", "base:head", "--sql")
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        conn.exec_driver_sql(release_sql)
    alembic("check")
    # The release SQL must land the database on this checkout's current head,
    # resolved from the script directory rather than a hardcoded revision.
    heads = alembic("heads").strip().splitlines()
    assert len(heads) == 1
    assert heads[0].split()[0] in alembic("current")

    # Change a table model only in the temporary copy and exercise the real template.
    model = staged_backend / "app/models/book.py"
    with model.open("a", encoding="utf-8") as stream:
        stream.write("\n    edition: int | None = Field(default=None)\n")
    alembic("revision", "--autogenerate", "-m", "add edition")
    revision, = (staged_backend / "migrations/versions").glob("*_add_edition.py")
    assert "add_column" in revision.read_text(encoding="utf-8")
    alembic("upgrade", "head")
    assert "edition" in {c["name"] for c in inspect(engine).get_columns("book")}
    alembic("check")
    alembic("downgrade", "-1")
    assert "edition" not in {c["name"] for c in inspect(engine).get_columns("book")}
    alembic("downgrade", "base")
    assert not inspect(engine).has_table("book")
    alembic("upgrade", "0001_book_catalog")

    with engine.begin() as conn:
        conn.exec_driver_sql("""
            INSERT INTO book (slug, title_en, title_ti, author_en, author_ti,
                description_en, description_ti, book_format, category, price_ugx,
                price_usd, stock_quantity, is_active, created_at)
            VALUES ('saved', 'Book', 'መጽሓፍ', 'Author', 'ደራሲ', 'Story', 'ዛንታ',
                    'ebook', 'fiction', 12000, 3.00, 1, true, CURRENT_TIMESTAMP)
        """)
    refused = run_cli(staged_backend, url, "-m", "alembic", "downgrade", "base")
    assert refused.returncode != 0 and "contains data" in refused.stderr
    with engine.connect() as conn:
        assert conn.exec_driver_sql("SELECT title_ti FROM book").scalar_one() == "መጽሓፍ"
        assert conn.exec_driver_sql("SELECT version_num FROM alembic_version").scalar_one() == "0001_book_catalog"

    alembic("upgrade", "0002_identity")
    with engine.begin() as conn:
        assert conn.exec_driver_sql("SELECT title_ti FROM book").scalar_one() == "መጽሓፍ"
        assert conn.exec_driver_sql("SELECT count(*) FROM meadi_account").scalar_one() == 0
        conn.exec_driver_sql("""
            INSERT INTO meadi_account (username, password_hash, role, is_active, failed_attempts)
            VALUES ('test-reader', 'unusable', 'customer', false, 0)
        """)
    refused = run_cli(staged_backend, url, "-m", "alembic", "downgrade", "0001_book_catalog")
    assert refused.returncode != 0 and "contain data" in refused.stderr
    with engine.connect() as conn:
        assert conn.exec_driver_sql("SELECT username FROM meadi_account").scalar_one() == "test-reader"
        assert conn.exec_driver_sql("SELECT version_num FROM alembic_version").scalar_one() == "0002_identity"
