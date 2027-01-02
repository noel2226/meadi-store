"""Transactional stock changes and administrator inventory queries."""

from datetime import datetime
from typing import Literal

from sqlalchemy import func
from sqlalchemy.exc import SQLAlchemyError
from sqlmodel import Session, col, or_, select

from app.models.book import Book
from app.models.identity import Account
from app.models.inventory import StockMovement
from app.schemas.inventory import InventoryRow, MovementPage, MovementRead, StockStatus


MAX_QUANTITY = 2147483647
MovementType = Literal["initial", "increase", "decrease", "set"]


class StockConflictError(Exception):
    """The requested adjustment would put stock outside the supported range."""


def stock_status(quantity: int, threshold: int) -> StockStatus:
    if quantity == 0:
        return "out_of_stock"
    if quantity <= threshold:
        return "low_stock"
    return "in_stock"


def record_stock_change(
    session: Session,
    book: Book,
    *,
    new_quantity: int,
    admin_id: int,
    movement_type: MovementType,
    reason: str,
    notes: str | None = None,
) -> StockMovement:
    """Stage a stock change and its audit row in the caller's transaction.

    Callers must lock an existing book row before invoking this function. An
    initial movement can be staged immediately after flushing a new book.
    """
    if book.id is None:
        raise ValueError("Flush the book before recording its initial stock.")
    if type(new_quantity) is not int or not 0 <= new_quantity <= MAX_QUANTITY:
        raise StockConflictError("Stock must remain between zero and 2147483647 units.")
    previous = 0 if movement_type == "initial" else book.stock_quantity
    if movement_type == "increase" and new_quantity <= previous:
        raise ValueError("An increase must add stock.")
    if movement_type == "decrease" and new_quantity >= previous:
        raise ValueError("A decrease must remove stock.")
    if movement_type != "initial" and admin_id is None:
        raise ValueError("An administrator is required for stock adjustments.")
    movement = StockMovement(
        book_id=book.id,
        admin_id=admin_id,
        previous_quantity=previous,
        change_quantity=new_quantity - previous,
        new_quantity=new_quantity,
        movement_type=movement_type,
        reason=reason,
        notes=notes,
    )
    book.stock_quantity = new_quantity
    session.add(book)
    session.add(movement)
    return movement


def _row(book: Book, last_updated: datetime | None) -> InventoryRow:
    return InventoryRow(
        book_id=book.id,
        slug=book.slug,
        title_en=book.title_en,
        title_ti=book.title_ti,
        author_en=book.author_en,
        author_ti=book.author_ti,
        cover_image_url=book.cover_image_url,
        stock_quantity=book.stock_quantity,
        low_stock_threshold=book.low_stock_threshold,
        status=stock_status(book.stock_quantity, book.low_stock_threshold),
        last_updated=last_updated or book.created_at,
    )


def _last_movement_subquery():
    return (
        select(
            StockMovement.book_id,
            func.max(StockMovement.created_at).label("last_updated"),
        )
        .group_by(StockMovement.book_id)
        .subquery()
    )


def list_inventory(
    session: Session, *, search: str | None = None, status: StockStatus | None = None
) -> list[InventoryRow]:
    latest = _last_movement_subquery()
    statement = select(Book, latest.c.last_updated).outerjoin(
        latest, col(Book.id) == latest.c.book_id
    )
    if search and search.strip():
        term = search.strip()
        statement = statement.where(
            or_(
                col(Book.title_en).icontains(term, autoescape=True),
                col(Book.title_ti).icontains(term, autoescape=True),
            )
        )
    if status == "out_of_stock":
        statement = statement.where(Book.stock_quantity == 0)
    elif status == "low_stock":
        statement = statement.where(Book.stock_quantity > 0, Book.stock_quantity <= Book.low_stock_threshold)
    elif status == "in_stock":
        statement = statement.where(Book.stock_quantity > Book.low_stock_threshold)
    records = session.exec(statement.order_by(col(Book.id))).all()
    return [_row(book, last_updated) for book, last_updated in records]


def get_inventory(session: Session, book_id: int) -> InventoryRow | None:
    book = session.get(Book, book_id)
    if book is None:
        return None
    last_updated = session.exec(
        select(func.max(StockMovement.created_at)).where(StockMovement.book_id == book_id)
    ).one()
    return _row(book, last_updated)


def adjust_stock(
    session: Session,
    book_id: int,
    *,
    admin_id: int,
    action: Literal["increase", "decrease", "set"],
    quantity: int,
    reason: str,
    notes: str | None,
) -> InventoryRow | None:
    # PostgreSQL holds this row lock until the stock and movement commit together.
    book = session.exec(select(Book).where(Book.id == book_id).with_for_update()).one_or_none()
    if book is None:
        return None
    if action == "increase":
        new_quantity = book.stock_quantity + quantity
    elif action == "decrease":
        new_quantity = book.stock_quantity - quantity
    else:
        new_quantity = quantity
    movement = record_stock_change(
        session,
        book,
        new_quantity=new_quantity,
        admin_id=admin_id,
        movement_type=action,
        reason=reason,
        notes=notes,
    )
    try:
        session.commit()
        session.refresh(movement)
        session.refresh(book)
    except SQLAlchemyError:
        session.rollback()
        raise
    return _row(book, movement.created_at)


def set_threshold(session: Session, book_id: int, threshold: int) -> InventoryRow | None:
    book = session.exec(select(Book).where(Book.id == book_id).with_for_update()).one_or_none()
    if book is None:
        return None
    book.low_stock_threshold = threshold
    try:
        session.commit()
        session.refresh(book)
    except SQLAlchemyError:
        session.rollback()
        raise
    return get_inventory(session, book_id)


def list_movements(
    session: Session, *, book_id: int | None, limit: int, offset: int
) -> MovementPage:
    conditions = [StockMovement.book_id == book_id] if book_id is not None else []
    total = session.exec(select(func.count(StockMovement.id)).where(*conditions)).one()
    statement = (
        select(StockMovement, Book.title_en, Book.title_ti, Account.email, Account.username)
        .join(Book, StockMovement.book_id == Book.id)
        .outerjoin(Account, StockMovement.admin_id == Account.id)
        .where(*conditions)
        .order_by(col(StockMovement.created_at).desc(), col(StockMovement.id).desc())
        .limit(limit)
        .offset(offset)
    )
    items = [
        MovementRead(
            id=movement.id,
            book_id=movement.book_id,
            book_title_en=title_en,
            book_title_ti=title_ti,
            previous_quantity=movement.previous_quantity,
            change_quantity=movement.change_quantity,
            new_quantity=movement.new_quantity,
            movement_type=movement.movement_type,
            reason=movement.reason,
            notes=movement.notes,
            administrator=email or username,
            created_at=movement.created_at,
        )
        for movement, title_en, title_ti, email, username in session.exec(statement).all()
    ]
    return MovementPage(items=items, total=total)
