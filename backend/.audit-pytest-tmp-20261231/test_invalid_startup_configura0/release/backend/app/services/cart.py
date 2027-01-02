"""Persistent carts priced and checked against current catalog records."""
from datetime import UTC, datetime

from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, col, select

from app.models.book import Book
from app.models.cart import ShoppingCart, ShoppingCartItem

MAX_QUANTITY = 2147483647


class CartError(Exception):
    def __init__(self, message: str, status: int = 409):
        self.status = status
        super().__init__(message)


def _available(book: Book, quantity: int, currency: str):
    if not book.is_active:
        raise CartError("This book is no longer available.")
    if quantity < 1 or quantity > MAX_QUANTITY:
        raise CartError("Quantity must be a positive whole number.", 422)
    if book.stock_quantity < quantity:
        raise CartError("Requested quantity exceeds available stock.")
    price = book.price_ugx if currency == "UGX" else book.price_usd
    if price is None:
        raise CartError(f"This book has no {currency} price.")
    return price


def _cart(session: Session, customer_id: int, lock=True) -> ShoppingCart:
    query = select(ShoppingCart).where(ShoppingCart.customer_id == customer_id)
    if lock:
        query = query.with_for_update()
    cart = session.exec(query).one_or_none()
    if cart is None:
        cart = ShoppingCart(customer_id=customer_id)
        session.add(cart)
        try:
            session.flush()
        except IntegrityError:
            session.rollback()
            cart = session.exec(query).one()
    return cart


def serialize(session: Session, cart: ShoppingCart) -> dict:
    items = session.exec(select(ShoppingCartItem, Book).join(Book, Book.id == ShoppingCartItem.book_id)
                         .where(ShoppingCartItem.cart_id == cart.id).order_by(col(ShoppingCartItem.id))).all()
    result, subtotal, count = [], 0, 0
    for item, book in items:
        price = book.price_ugx if cart.currency == "UGX" else book.price_usd
        available = book.is_active and book.stock_quantity >= item.quantity and price is not None
        unit = price if price is not None else 0
        result.append({"id": item.id, "book_id": book.id, "slug": book.slug,
            "title_en": book.title_en, "title_ti": book.title_ti, "author_en": book.author_en,
            "author_ti": book.author_ti, "book_format": book.book_format,
            "cover_image_url": book.cover_image_url, "quantity": item.quantity,
            "unit_price": str(unit), "line_subtotal": str(unit * item.quantity),
            "stock_quantity": book.stock_quantity, "is_active": book.is_active,
            "available": available})
        if available:
            subtotal += unit * item.quantity
        count += item.quantity
    return {"id": cart.id, "currency": cart.currency, "items": result,
            "item_count": count, "subtotal": str(subtotal)}


def get_cart(session: Session, customer_id: int) -> dict:
    cart = _cart(session, customer_id)
    session.commit()
    return serialize(session, cart)


def add_item(session: Session, customer_id: int, book_id: int, quantity: int) -> dict:
    cart = _cart(session, customer_id)
    book = session.exec(select(Book).where(Book.id == book_id).with_for_update()).one_or_none()
    if book is None:
        raise CartError("Book not found.", 404)
    existing = session.exec(select(ShoppingCartItem).where(
        ShoppingCartItem.cart_id == cart.id, ShoppingCartItem.book_id == book_id).with_for_update()).one_or_none()
    wanted = quantity + (existing.quantity if existing else 0)
    _available(book, wanted, cart.currency)
    if existing:
        existing.quantity = wanted
        existing.updated_at = datetime.now(UTC)
    else:
        session.add(ShoppingCartItem(cart_id=cart.id, book_id=book_id, quantity=quantity))
    cart.updated_at = datetime.now(UTC)
    session.commit()
    session.refresh(cart)
    return serialize(session, cart)


def update_item(session: Session, customer_id: int, item_id: int, quantity: int) -> dict:
    cart = _cart(session, customer_id)
    item = session.exec(select(ShoppingCartItem).where(
        ShoppingCartItem.id == item_id, ShoppingCartItem.cart_id == cart.id).with_for_update()).one_or_none()
    if item is None:
        raise CartError("Cart item not found.", 404)
    book = session.exec(select(Book).where(Book.id == item.book_id).with_for_update()).one()
    _available(book, quantity, cart.currency)
    item.quantity = quantity
    item.updated_at = cart.updated_at = datetime.now(UTC)
    session.commit()
    return serialize(session, cart)


def remove_item(session: Session, customer_id: int, item_id: int) -> dict:
    cart = _cart(session, customer_id)
    item = session.exec(select(ShoppingCartItem).where(
        ShoppingCartItem.id == item_id, ShoppingCartItem.cart_id == cart.id).with_for_update()).one_or_none()
    if item is None:
        raise CartError("Cart item not found.", 404)
    session.delete(item)
    cart.updated_at = datetime.now(UTC)
    session.commit()
    return serialize(session, cart)


def clear_cart(session: Session, customer_id: int) -> dict:
    cart = _cart(session, customer_id)
    for item in session.exec(select(ShoppingCartItem).where(ShoppingCartItem.cart_id == cart.id)).all():
        session.delete(item)
    cart.updated_at = datetime.now(UTC)
    session.commit()
    return serialize(session, cart)


def set_currency(session: Session, customer_id: int, currency: str) -> dict:
    if currency not in {"UGX", "USD"}:
        raise CartError("Currency must be UGX or USD.", 422)
    cart = _cart(session, customer_id)
    records = session.exec(select(ShoppingCartItem, Book).join(Book, Book.id == ShoppingCartItem.book_id)
                           .where(ShoppingCartItem.cart_id == cart.id).with_for_update()).all()
    for _, book in records:
        if (book.price_ugx if currency == "UGX" else book.price_usd) is None:
            raise CartError(f"A book in this cart has no {currency} price.")
    cart.currency = currency
    cart.updated_at = datetime.now(UTC)
    session.commit()
    return serialize(session, cart)


def merge(session: Session, customer_id: int, guest_items: list[dict], currency: str, merge_id: str) -> dict:
    cart = _cart(session, customer_id)
    if currency not in {"UGX", "USD"}:
        raise CartError("Currency must be UGX or USD.", 422)
    if cart.last_merge_id == merge_id:
        session.commit()
        return serialize(session, cart)
    existing = {item.book_id: item for item in session.exec(select(ShoppingCartItem).where(
        ShoppingCartItem.cart_id == cart.id).with_for_update()).all()}
    requested = {}
    for entry in guest_items:
        book_id, quantity = entry.get("book_id"), entry.get("quantity")
        if type(book_id) is not int or type(quantity) is not int or quantity < 1 or quantity > MAX_QUANTITY:
            raise CartError("Guest cart contains an invalid item.", 422)
        total = requested.get(book_id, 0) + quantity
        if total > MAX_QUANTITY:
            raise CartError("Guest cart quantity is too large.", 422)
        requested[book_id] = total
    books = session.exec(select(Book).where(col(Book.id).in_(requested)).with_for_update()).all() if requested else []
    by_id = {book.id: book for book in books}
    for book_id, quantity in requested.items():
        if book_id not in by_id:
            raise CartError("A book in the guest cart no longer exists.", 409)
        _available(by_id[book_id], quantity + (existing[book_id].quantity if book_id in existing else 0), currency)
    for book_id, quantity in requested.items():
        if book_id in existing:
            existing[book_id].quantity += quantity
            existing[book_id].updated_at = datetime.now(UTC)
        else:
            session.add(ShoppingCartItem(cart_id=cart.id, book_id=book_id, quantity=quantity))
    if requested:
        cart.currency = currency
    cart.last_merge_id = merge_id
    cart.updated_at = datetime.now(UTC)
    session.commit()
    return serialize(session, cart)
