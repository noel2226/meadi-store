"""Transactional administrative orders and stock reservations at confirmation."""

import secrets
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal

from sqlalchemy import func
from sqlalchemy.orm import selectinload
from sqlmodel import Session, col, or_, select

from app.models.book import Book
from app.models.customer import Customer, CustomerAddress
from app.models.identity import Account
from app.models.order import Order, OrderItem
from app.schemas.order import OrderItemRead, OrderOverview, OrderPage, OrderRead, OrderSummary
from app.services.inventory import StockConflictError, record_stock_change


TRANSITIONS = {
    "pending": {"confirmed", "cancelled"},
    "confirmed": {"processing", "cancelled"},
    "processing": {"ready_for_shipment", "cancelled"},
    "ready_for_shipment": {"shipped", "cancelled"},
    "shipped": {"delivered"},
    "delivered": set(),
    "cancelled": set(),
}


class OrderError(Exception):
    def __init__(self, message: str, status: int = 422):
        self.message = message
        self.status = status
        super().__init__(message)


def _snapshot(address: CustomerAddress) -> dict:
    return {key: getattr(address, key) for key in (
        "recipient_name", "phone", "country", "region", "city", "district",
        "street_address", "postal_code", "address_type",
    )}


def _address(session: Session, customer_id: int, address_id: int) -> dict:
    address = session.exec(select(CustomerAddress).where(
        CustomerAddress.id == address_id, CustomerAddress.customer_id == customer_id
    )).one_or_none()
    if address is None:
        raise OrderError("Address does not belong to this customer")
    return _snapshot(address)


def _read(order: Order) -> OrderRead:
    return OrderRead(
        **{key: getattr(order, key) for key in OrderRead.model_fields if key not in {"item_count", "items"}},
        item_count=sum(item.quantity for item in order.items),
        items=[OrderItemRead.model_validate(item, from_attributes=True) for item in order.items],
    )


def get_order(session: Session, order_id: int) -> OrderRead | None:
    order = session.exec(select(Order).options(selectinload(Order.items)).where(Order.id == order_id)).one_or_none()
    return _read(order) if order else None


def list_orders(session: Session, query) -> OrderPage:
    conditions = []
    if query.status:
        conditions.append(Order.status == query.status)
    if query.payment_status:
        conditions.append(Order.payment_status == query.payment_status)
    if query.customer_id:
        conditions.append(Order.customer_id == query.customer_id)
    if query.date_from:
        conditions.append(Order.created_at >= datetime.combine(query.date_from, time.min, tzinfo=UTC))
    if query.date_to and query.date_to != date.max:
        conditions.append(Order.created_at < datetime.combine(query.date_to + timedelta(days=1), time.min, tzinfo=UTC))
    if query.search and query.search.strip():
        term = query.search.strip()
        conditions.append(or_(col(Order.order_number).icontains(term, autoescape=True),
                              col(Order.customer_name).icontains(term, autoescape=True),
                              col(Order.customer_email).icontains(term, autoescape=True),
                              col(Order.customer_phone).icontains(term, autoescape=True)))
    total = session.exec(select(func.count(Order.id)).where(*conditions)).one()
    item_counts = (select(OrderItem.order_id, func.sum(OrderItem.quantity).label("item_count"))
                   .group_by(OrderItem.order_id).subquery())
    rows = session.exec(select(Order, item_counts.c.item_count)
                        .outerjoin(item_counts, Order.id == item_counts.c.order_id).where(*conditions)
                        .order_by(col(Order.created_at).desc(), col(Order.id).desc())
                        .offset((query.page - 1) * query.per_page).limit(query.per_page)).all()
    counts = dict(session.exec(select(Order.status, func.count(Order.id)).group_by(Order.status)).all())
    values = dict(session.exec(select(Order.currency, func.sum(Order.total_amount))
                               .where(Order.status != "cancelled").group_by(Order.currency)).all())
    overview = OrderOverview(total=sum(counts.values()), pending=counts.get("pending", 0),
                             confirmed=counts.get("confirmed", 0), processing=counts.get("processing", 0),
                             shipped=counts.get("shipped", 0), delivered=counts.get("delivered", 0),
                             cancelled=counts.get("cancelled", 0),
                             total_value_ugx=values.get("UGX") or Decimal("0"),
                             total_value_usd=values.get("USD") or Decimal("0"))
    return OrderPage(items=[OrderSummary(
        id=order.id, order_number=order.order_number, customer_id=order.customer_id,
        customer_name=order.customer_name, status=order.status,
        payment_status=order.payment_status, total_amount=order.total_amount,
        currency=order.currency, created_at=order.created_at, item_count=int(item_count or 0),
    ) for order, item_count in rows], total=total,
                     page=query.page, per_page=query.per_page, overview=overview)


def _locked_order(session: Session, order_id: int) -> Order | None:
    return session.exec(select(Order).where(Order.id == order_id).with_for_update()).one_or_none()


def _locked_books(session: Session, ids: list[int]) -> dict[int, Book]:
    records = session.exec(select(Book).where(col(Book.id).in_(sorted(set(ids))))
                           .order_by(col(Book.id)).with_for_update()).all()
    return {book.id: book for book in records}


def _check_money(subtotal: Decimal, shipping: Decimal, discount: Decimal) -> Decimal:
    total = subtotal + shipping - discount
    if discount > subtotal + shipping:
        raise OrderError("Discount cannot exceed subtotal plus shipping")
    if total >= Decimal("1000000000000"):
        raise OrderError("Order total exceeds the supported amount")
    return total


def create_order(session: Session, data) -> OrderRead:
    try:
        row = session.exec(select(Account, Customer).join(Customer, Customer.account_id == Account.id)
                           .where(Account.id == data.customer_id, Account.role == "customer")
                           .with_for_update()).one_or_none()
        if row is None:
            raise OrderError("Customer not found", 404)
        account, customer = row
        if customer.status != "active" or not account.is_active or not account.email_verified or not account.email:
            raise OrderError("Customer account is not eligible for orders", 409)
        shipping = _address(session, data.customer_id, data.shipping_address_id)
        billing = _address(session, data.customer_id, data.billing_address_id)
        books = _locked_books(session, [item.book_id for item in data.items])
        subtotal = Decimal("0.00")
        lines = []
        for requested in data.items:
            book = books.get(requested.book_id)
            if book is None or not book.is_active:
                raise OrderError(f"Book {requested.book_id} is unavailable", 409)
            if requested.quantity > book.stock_quantity:
                raise OrderError(f"Insufficient stock for {book.title_en}", 409)
            price = book.price_ugx if data.currency == "UGX" else book.price_usd
            amount = price * requested.quantity
            subtotal += amount
            lines.append((book, requested.quantity, price, amount))
        total = _check_money(subtotal, data.shipping_fee, data.discount_amount)
        order = Order(order_number=f"MEA-{datetime.now(UTC):%Y%m%d}-{secrets.token_hex(8).upper()}",
                      customer_id=data.customer_id, customer_name=(" ".join(filter(None, [customer.first_name, customer.last_name])) or account.email),
                      customer_email=account.email, customer_phone=customer.phone,
                      shipping_address=shipping, billing_address=billing, currency=data.currency,
                      subtotal=subtotal, shipping_fee=data.shipping_fee, discount_amount=data.discount_amount,
                      total_amount=total, customer_notes=data.customer_notes,
                      administrator_notes=data.administrator_notes)
        session.add(order)
        session.flush()
        for book, quantity, price, amount in lines:
            session.add(OrderItem(order_id=order.id, book_id=book.id, book_title=book.title_en,
                                  book_title_ti=book.title_ti, author=book.author_en,
                                  author_ti=book.author_ti, book_cover_image_url=book.cover_image_url,
                                  book_format=book.book_format,
                                  quantity=quantity, unit_price=price, currency=data.currency,
                                  line_subtotal=amount))
        session.commit()
        return get_order(session, order.id)
    except Exception:
        session.rollback()
        raise


def update_order(session: Session, order_id: int, changes: dict) -> OrderRead | None:
    try:
        order = _locked_order(session, order_id)
        if order is None:
            return None
        from app.models.payment import Payment
        from app.services.payments import order_totals, sync_order_status
        has_payments = bool(session.exec(select(func.count(Payment.id)).where(Payment.order_id == order_id)).one())
        restricted = {"shipping_address_id", "billing_address_id", "shipping_fee", "discount_amount", "customer_notes"}
        if restricted.intersection(changes) and order.status != "pending":
            raise OrderError("Addresses, fees, discounts, and customer notes can only change while pending", 409)
        if "shipping_address_id" in changes:
            order.shipping_address = _address(session, order.customer_id, changes.pop("shipping_address_id"))
        if "billing_address_id" in changes:
            order.billing_address = _address(session, order.customer_id, changes.pop("billing_address_id"))
        for key, value in changes.items():
            setattr(order, key, value)
        order.total_amount = _check_money(order.subtotal, order.shipping_fee, order.discount_amount)
        if has_payments:
            if order_totals(session, order).net_paid > order.total_amount:
                raise OrderError("Order total cannot be less than its net paid amount", 409)
            sync_order_status(session, order)
        order.updated_at = datetime.now(UTC)
        session.add(order)
        session.commit()
        return get_order(session, order_id)
    except Exception:
        session.rollback()
        raise


def stage_status_change(session: Session, order: Order, status: str, admin_id: int,
                        *, from_delivery: bool = False) -> None:
    """Apply a validated order transition in the caller's transaction.

    Delivery Management calls this while holding the order lock, then commits
    the delivery, history row, and order status together.
    """
    if status not in TRANSITIONS[order.status]:
        raise OrderError("Invalid order status transition", 409)
    if not from_delivery and status in {"shipped", "delivered", "cancelled"}:
        from app.models.delivery import Delivery
        delivery = session.exec(select(Delivery).where(Delivery.order_id == order.id)).one_or_none()
        if delivery and (status != "cancelled" or delivery.status != "cancelled"):
            raise OrderError("Manage this transition through the delivery, or cancel the delivery first", 409)
    if status == "confirmed" or (status == "cancelled" and order.inventory_deducted):
        items = session.exec(select(OrderItem).where(OrderItem.order_id == order.id)
                             .order_by(col(OrderItem.book_id))).all()
        books = _locked_books(session, [item.book_id for item in items if item.book_id is not None])
        if len(books) != len(items):
            raise OrderError("An ordered book is no longer available", 409)
        for item in items:
            book = books[item.book_id]
            if status == "confirmed" and (not book.is_active or book.stock_quantity < item.quantity):
                raise OrderError(f"Insufficient available stock for {item.book_title}", 409)
            if status == "cancelled" and book.stock_quantity + item.quantity > 2147483647:
                raise OrderError("Restoring this order would exceed the stock limit", 409)
        for item in items:
            book = books[item.book_id]
            new_quantity = book.stock_quantity + (item.quantity if status == "cancelled" else -item.quantity)
            record_stock_change(session, book, new_quantity=new_quantity, admin_id=admin_id,
                                movement_type="increase" if status == "cancelled" else "decrease",
                                reason="order_cancelled" if status == "cancelled" else "order_confirmed",
                                notes=order.order_number)
        order.inventory_deducted = status != "cancelled"
    order.status = status
    order.fulfillment_status = status if status in {"processing", "ready_for_shipment", "shipped", "delivered", "cancelled"} else "pending"
    order.updated_at = datetime.now(UTC)
    session.add(order)


def change_status(session: Session, order_id: int, status: str, admin_id: int) -> OrderRead | None:
    try:
        order = _locked_order(session, order_id)
        if order is None:
            return None
        stage_status_change(session, order, status, admin_id)
        session.commit()
        return get_order(session, order_id)
    except StockConflictError as error:
        session.rollback()
        raise OrderError(str(error), 409) from error
    except Exception:
        session.rollback()
        raise
