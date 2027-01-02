from collections.abc import Sequence

from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, col, or_, select

from app.models.book import Book
from app.models.inventory import StockMovement
from app.schemas.book import BookCreate, BookUpdate
from app.services.image_service import bind_book_cover
from app.services.inventory import record_stock_change


class DuplicateSlugError(Exception):
    pass


class BookHasInventoryHistoryError(Exception):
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


def _rollback_book_error(session: Session, error: IntegrityError, *, slug: str, book_id: int | None) -> None:
    # The caller captures these values before a failed flush can expire the ORM instance.
    session.rollback()
    diag = getattr(error.orig, "diag", None)
    if diag is not None:
        if diag.constraint_name == "uq_book_slug":
            raise DuplicateSlugError(slug) from error
    else:
        existing_id = session.exec(select(Book.id).where(Book.slug == slug)).first()
        if existing_id is not None and existing_id != book_id:
            raise DuplicateSlugError(slug) from error
    raise error


def _commit_book(session: Session, book: Book) -> Book:
    slug, book_id = book.slug, book.id
    try:
        session.commit()
    except IntegrityError as error:
        _rollback_book_error(session, error, slug=slug, book_id=book_id)
    session.refresh(book)
    return book


def create_book(session: Session, payload: BookCreate, admin_id: int) -> Book:
    book = Book.model_validate(payload)
    slug = book.slug
    initial_quantity = book.stock_quantity
    book.stock_quantity = 0
    session.add(book)
    try:
        session.flush()
    except IntegrityError as error:
        _rollback_book_error(session, error, slug=slug, book_id=None)
    try:
        bind_book_cover(session, book.id, None, book.cover_image_url)
    except ValueError:
        session.rollback()
        raise
    record_stock_change(
        session, book, new_quantity=initial_quantity, admin_id=admin_id,
        movement_type="initial", reason="Initial stock",
    )
    return _commit_book(session, book)


def update_book(session: Session, book_id: int, payload: BookUpdate, admin_id: int) -> Book | None:
    book = session.exec(select(Book).where(Book.id == book_id).with_for_update()).one_or_none()
    if book is None:
        return None
    changes = payload.model_dump(exclude_unset=True)
    requested_quantity = changes.pop("stock_quantity", None)
    try:
        bind_book_cover(session, book_id, book.cover_image_url,
                        changes.get("cover_image_url", book.cover_image_url))
    except ValueError:
        session.rollback()
        raise
    book.sqlmodel_update(changes)
    if requested_quantity is not None and requested_quantity != book.stock_quantity:
        record_stock_change(
            session, book, new_quantity=requested_quantity, admin_id=admin_id,
            movement_type="set", reason="Book catalog stock update",
        )
    return _commit_book(session, book)


def delete_book(session: Session, book_id: int) -> bool:
    book = session.exec(select(Book).where(Book.id == book_id).with_for_update()).one_or_none()
    if book is None:
        return False
    if session.exec(select(StockMovement.id).where(StockMovement.book_id == book_id)).first() is not None:
        session.rollback()
        raise BookHasInventoryHistoryError()
    session.delete(book)
    try:
        session.commit()
    except IntegrityError as error:
        session.rollback()
        if getattr(getattr(error.orig, "diag", None), "constraint_name", None) == "stock_movement_book_id_fkey":
            raise BookHasInventoryHistoryError() from error
        raise
    return True
