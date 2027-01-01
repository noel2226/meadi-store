"""Check PostgreSQL connectivity without starting Flask or changing the schema."""

import sys

from sqlalchemy.exc import DBAPIError

from app.core.config import Settings
from app.core.database import create_database_engine


def main() -> int:
    try:
        engine = create_database_engine(Settings())
        try:
            with engine.connect() as connection:
                result = connection.exec_driver_sql("SELECT 1").scalar_one()
        finally:
            engine.dispose()
    except DBAPIError:
        print("FAIL: PostgreSQL could not complete SELECT 1. Check the host, TLS settings and database access.", file=sys.stderr)
        return 1
    except Exception:
        # Parser and driver messages can include private connection details.
        print("FAIL: Check DATABASE_URL and the installed PostgreSQL driver.", file=sys.stderr)
        return 1

    if result != 1:
        print("FAIL: SELECT 1 returned an unexpected result.", file=sys.stderr)
        return 1
    print("SUCCESS: Connected to PostgreSQL and SELECT 1 returned 1.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
