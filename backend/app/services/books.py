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


def _commit_book(session: Session, book: Book) -> Book:
    # Rollback expires the instance, so capture the proposed slug before writing.
    slug, book_id = book.slug, book.id
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        diag = getattr(exc.orig, "diag", None)
        if diag is not None:  # PostgreSQL reports the exact constraint, even for concurrent writes.
            if diag.constraint_name == "uq_book_slug":
                raise DuplicateSlugError(slug) from exc
        else:
            existing_id = session.exec(select(Book.id).where(Book.slug == slug)).first()
            if existing_id is not None and existing_id != book_id:
                raise DuplicateSlugError(slug) from exc
        raise
    session.refresh(book)
    return book


def create_book(session: Session, payload: BookCreate) -> Book:
    book = Book.model_validate(payload)
    session.add(book)
    return _commit_book(session, book)


def update_book(session: Session, book_id: int, payload: BookUpdate) -> Book | None:
    book = session.get(Book, book_id)
    if book is None:
        return None
    book.sqlmodel_update(payload.model_dump(exclude_unset=True))
    return _commit_book(session, book)


def delete_book(session: Session, book_id: int) -> bool:
    book = session.get(Book, book_id)
    if book is None:
        return False
    session.delete(book)
    session.commit()
    return True
