from collections.abc import Sequence

from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, col, or_, select

from app.models.book import Book
from app.schemas.book import BookCreate, BookUpdate


class DuplicateSlugError(Exception):
    pass


def list_books(
    session: Session, *, category: str | None, search: str | None, include_inactive: bool = False
) -> Sequence[Book]:
    statement = select(Book)
    if not include_inactive:
        statement = statement.where(col(Book.is_active).is_(True))
    if category:
        statement = statement.where(Book.category == category)
    if search:
        statement = statement.where(
            or_(
                col(Book.title_en).icontains(search, autoescape=True),
                col(Book.title_ti).icontains(search, autoescape=True),
                col(Book.author_en).icontains(search, autoescape=True),
                col(Book.author_ti).icontains(search, autoescape=True),
            )
        )
    return session.exec(statement.order_by(col(Book.id))).all()


def active_book_by_slug(session: Session, slug: str) -> Book | None:
    statement = select(Book).where(Book.slug == slug, col(Book.is_active).is_(True))
    return session.exec(statement).one_or_none()


def create_book(session: Session, payload: BookCreate) -> Book:
    book = Book.model_validate(payload)
    session.add(book)
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        existing_id = session.exec(select(Book.id).where(Book.slug == payload.slug)).first()
        if existing_id is not None:
            raise DuplicateSlugError(payload.slug) from exc
        raise
    session.refresh(book)
    return book


def update_book(session: Session, book_id: int, payload: BookUpdate) -> Book | None:
    book = session.get(Book, book_id)
    if book is None:
        return None
    book.sqlmodel_update(payload.model_dump(exclude_unset=True))
    session.commit()
    session.refresh(book)
    return book


def delete_book(session: Session, book_id: int) -> bool:
    book = session.get(Book, book_id)
    if book is None:
        return False
    session.delete(book)
    session.commit()
    return True
