from collections.abc import Iterator

from fastapi import HTTPException, Request, status
from sqlalchemy.exc import InterfaceError, OperationalError
from sqlmodel import Session, create_engine

from .config import settings

engine = create_engine(
    settings.database_url,
    connect_args={"charset": "utf8mb4"},
    pool_pre_ping=True,
    pool_recycle=280,
)

DATABASE_HELP = (
    "The book database is unavailable. Check MySQL access and DATABASE_URL in "
    "backend/.env, then restart the API."
)


def get_session(request: Request) -> Iterator[Session]:
    if not request.app.state.book_tables_ready:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, DATABASE_HELP)
    try:
        with Session(engine) as session:
            yield session
    except (OperationalError, InterfaceError):
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, DATABASE_HELP) from None
