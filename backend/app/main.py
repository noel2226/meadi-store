import logging
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Response, status
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.exc import IntegrityError, InterfaceError, OperationalError
from sqlmodel import Session, SQLModel, col, or_, select

from app.core.database import DATABASE_HELP, engine, get_session
from app.models.book import Book, BookCreate, BookRead, BookUpdate


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        SQLModel.metadata.create_all(engine)
    except (OperationalError, InterfaceError) as exc:
        app.state.book_tables_ready = False
        hints = [DATABASE_HELP]
        if engine.url.username == "user" and engine.url.password == "password":
            hints.append("DATABASE_URL contains the example credentials.")
        if exc.orig.args and isinstance(exc.orig.args[0], int):
            hints.append(f"MySQL error {exc.orig.args[0]}.")
        logging.getLogger(__name__).warning(" ".join(hints))
    else:
        app.state.book_tables_ready = True
    try:
        yield
    finally:
        engine.dispose()


app = FastAPI(title="Meadi Store API", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
)

SessionDep = Annotated[Session, Depends(get_session)]


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/books", response_model=list[BookRead])
def list_books(
    session: SessionDep, category: str | None = None, search: str | None = None
):
    statement = select(Book).where(col(Book.is_active).is_(True))
    if category:
        statement = statement.where(Book.category == category)
    if search:
        statement = statement.where(
            or_(
                col(Book.title_en).contains(search, autoescape=True),
                col(Book.title_ti).contains(search, autoescape=True),
                col(Book.author_en).contains(search, autoescape=True),
                col(Book.author_ti).contains(search, autoescape=True),
            )
        )
    return session.exec(statement.order_by(col(Book.id))).all()


@app.get("/api/books/{slug}", response_model=BookRead)
def get_book(slug: str, session: SessionDep):
    book = session.exec(
        select(Book).where(Book.slug == slug, col(Book.is_active).is_(True))
    ).one_or_none()
    if book is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Book not found")
    return book


@app.post("/api/books", response_model=BookRead, status_code=status.HTTP_201_CREATED)
def create_book(payload: BookCreate, session: SessionDep):
    book = Book.model_validate(payload)
    session.add(book)
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        existing_id = session.exec(select(Book.id).where(Book.slug == payload.slug)).first()
        if existing_id is not None:
            raise HTTPException(
                status.HTTP_409_CONFLICT, "Book slug already exists"
            ) from exc
        raise
    session.refresh(book)
    return book


def get_book_by_id(book_id: int, session: Session) -> Book:
    book = session.get(Book, book_id)
    if book is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Book not found")
    return book


@app.patch("/api/books/{book_id}", response_model=BookRead)
def update_book(book_id: int, payload: BookUpdate, session: SessionDep):
    book = get_book_by_id(book_id, session)
    book.sqlmodel_update(payload.model_dump(exclude_unset=True))
    session.commit()
    session.refresh(book)
    return book


@app.delete("/api/books/{book_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_book(book_id: int, session: SessionDep):
    book = get_book_by_id(book_id, session)
    session.delete(book)
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
