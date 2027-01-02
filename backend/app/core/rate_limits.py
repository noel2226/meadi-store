"""Shared authentication quotas, persisted across Passenger workers."""

import hashlib
import math
from datetime import UTC, datetime, timedelta

from sqlalchemy import case, delete
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from app.core.database import get_session
from app.models.identity import ResetRateLimit


def consume_auth_quota(scope: str, source: str, limit: int, window_seconds: int) -> int:
    """Return zero when allowed, or seconds until retry. Commit before hashing.

    Atomic UPSERT avoids first-request races and lost updates across workers.
    Only the test database uses SQLite. Raw client addresses are not stored.
    """
    session = get_session()
    now = datetime.now(UTC)
    key = hashlib.sha256(f"auth:{scope}:{source}".encode()).hexdigest()
    table = ResetRateLimit.__table__
    insert = sqlite_insert if session.get_bind().dialect.name == "sqlite" else postgres_insert
    expired = table.c.expires_at <= now
    statement = insert(table).values(key=key, hits=1, expires_at=now + timedelta(seconds=window_seconds))
    statement = statement.on_conflict_do_update(
        index_elements=[table.c.key],
        set_={
            "hits": case((expired, 1), else_=table.c.hits + 1),
            "expires_at": case((expired, statement.excluded.expires_at), else_=table.c.expires_at),
        },
        where=expired | (table.c.hits < limit),
    ).returning(table.c.key)
    allowed = session.execute(statement).scalar_one_or_none() is not None
    retry = 0
    if not allowed:
        expires = session.get(ResetRateLimit, key).expires_at
        if expires.tzinfo is None:
            expires = expires.replace(tzinfo=UTC)
        retry = max(1, math.ceil((expires - now).total_seconds()))
    # Release this source's lock before housekeeping touches other sources.
    session.commit()
    # Expired counters, including recovery counters, are no longer needed.
    session.execute(delete(ResetRateLimit).where(table.c.expires_at <= now))
    session.commit()
    return retry
