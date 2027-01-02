"""Bounded dashboard queries over the existing order, payment and stock ledgers."""

from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal

from sqlalchemy import case, func
from sqlmodel import Session, col, select

from app.models.book import Book
from app.models.customer import Customer
from app.models.delivery import Delivery, DeliveryProvider, DeliveryStatusHistory
from app.models.inventory import StockMovement
from app.models.order import ORDER_STATUSES, Order
from app.models.payment import Payment, PaymentMethod, PaymentRefund, PaymentStatusHistory
from app.schemas.dashboard import DashboardSummary
from app.services import payments


PAYMENT_STATUSES = ("pending", "processing", "paid", "failed", "cancelled", "refunded", "partially_refunded")
DELIVERY_STATUSES = ("pending", "preparing", "ready_for_pickup", "shipped", "in_transit",
                     "out_for_delivery", "delivered", "failed", "returned", "cancelled")
CUSTOMER_STATUSES = ("active", "suspended", "deactivated")
ZERO = Decimal("0.00")


def _currencies(rows) -> dict[str, Decimal]:
    values = dict(rows)
    return {currency: Decimal(str(values.get(currency) or 0)).quantize(ZERO) for currency in ("UGX", "USD")}


def _status_counts(session: Session, model, statuses: tuple[str, ...]) -> dict:
    rows = session.exec(select(model.status, func.count()).group_by(model.status)).all()
    counts = {status: 0 for status in statuses}
    counts.update({status: count for status, count in rows})
    return {"total": sum(counts.values()), "by_status": counts}


def _outstanding(session: Session) -> dict[str, Decimal]:
    # The same accounting rule as payments.order_totals, aggregated by order to
    # avoid counting an order twice when it has several payment/refund records.
    paid = (select(Payment.order_id, func.sum(Payment.amount).label("amount"))
            .where(col(Payment.paid_at).is_not(None)).group_by(Payment.order_id).subquery())
    refunded = (select(Payment.order_id, func.sum(PaymentRefund.amount).label("amount"))
                .join(PaymentRefund, PaymentRefund.payment_id == Payment.id)
                .where(PaymentRefund.status == "completed")
                .group_by(Payment.order_id).subquery())
    balance = Order.total_amount - func.coalesce(paid.c.amount, 0) + func.coalesce(refunded.c.amount, 0)
    collectible = case((balance > 0, balance), else_=0)
    rows = session.exec(select(Order.currency, func.sum(collectible))
                        .outerjoin(paid, paid.c.order_id == Order.id)
                        .outerjoin(refunded, refunded.c.order_id == Order.id)
                        .where(Order.status != "cancelled").group_by(Order.currency)).all()
    return _currencies(rows)


def _trend(session: Session, start: date, end: date) -> list[dict]:
    start_at = datetime.combine(start, time.min, tzinfo=UTC)
    def utc_day(column):
        if session.bind.dialect.name == "postgresql":
            return func.date(func.timezone("UTC", column))
        return func.date(column)

    days = (end - start).days + 1
    timeline = {start + timedelta(days=offset): {"UGX": ZERO, "USD": ZERO, "orders": 0}
                for offset in range(days)}
    paid_day = utc_day(Payment.paid_at)
    paid_days = session.exec(select(paid_day, Payment.currency, func.sum(Payment.amount))
                             .where(col(Payment.paid_at).is_not(None), Payment.paid_at >= start_at)
                             .group_by(paid_day, Payment.currency)).all()
    for day, currency, amount in paid_days:
        key = date.fromisoformat(str(day)[:10])
        if key in timeline:
            timeline[key][currency] += amount
    refund_day = utc_day(PaymentRefund.verified_at)
    refund_days = session.exec(select(refund_day, PaymentRefund.currency,
                                      func.sum(PaymentRefund.amount))
                               .where(PaymentRefund.status == "completed", PaymentRefund.verified_at >= start_at)
                               .group_by(refund_day, PaymentRefund.currency)).all()
    for day, currency, amount in refund_days:
        key = date.fromisoformat(str(day)[:10])
        if key in timeline:
            timeline[key][currency] -= amount
    order_day = utc_day(Order.created_at)
    order_days = session.exec(select(order_day, func.count(Order.id))
                              .where(Order.created_at >= start_at)
                              .group_by(order_day)).all()
    for day, count in order_days:
        key = date.fromisoformat(str(day)[:10])
        if key in timeline:
            timeline[key]["orders"] = count
    return [{"date": day, "sales": {"UGX": data["UGX"], "USD": data["USD"]},
             "orders": data["orders"]} for day, data in timeline.items()]


def _recent_activity(session: Session, start_at: datetime) -> list[dict]:
    events = []
    order_rows = session.exec(select(Order.id, Order.order_number, Order.created_at)
                              .where(Order.created_at >= start_at)
                              .order_by(col(Order.created_at).desc(), col(Order.id).desc()).limit(8)).all()
    events.extend({"kind": "order", "title": f"New order {number}", "occurred_at": when,
                   "href": f"/adminmeadi/orders/{identifier}"} for identifier, number, when in order_rows)
    payment_rows = session.exec(select(PaymentStatusHistory.new_status, PaymentStatusHistory.created_at,
                                       Payment.id, Payment.reference)
                                .join(Payment, Payment.id == PaymentStatusHistory.payment_id)
                                .where(PaymentStatusHistory.created_at >= start_at)
                                .order_by(col(PaymentStatusHistory.created_at).desc(),
                                          col(PaymentStatusHistory.id).desc()).limit(8)).all()
    events.extend({"kind": "payment", "title": f"Payment {reference}: {status.replace('_', ' ')}",
                   "occurred_at": when, "href": f"/adminmeadi/payments/{identifier}"}
                  for status, when, identifier, reference in payment_rows)
    stock_rows = session.exec(select(StockMovement.created_at, Book.title_en)
                              .join(Book, Book.id == StockMovement.book_id)
                              .where(StockMovement.created_at >= start_at)
                              .order_by(col(StockMovement.created_at).desc(),
                                        col(StockMovement.id).desc()).limit(8)).all()
    events.extend({"kind": "stock", "title": f"Stock changed: {title}", "occurred_at": when,
                   "href": "/adminmeadi/inventory"} for when, title in stock_rows)
    delivery_rows = session.exec(select(DeliveryStatusHistory.new_status, DeliveryStatusHistory.created_at,
                                        Delivery.id, Delivery.reference)
                                 .join(Delivery, Delivery.id == DeliveryStatusHistory.delivery_id)
                                 .where(DeliveryStatusHistory.created_at >= start_at)
                                 .order_by(col(DeliveryStatusHistory.created_at).desc(),
                                           col(DeliveryStatusHistory.id).desc()).limit(8)).all()
    events.extend({"kind": "delivery", "title": f"Delivery {reference}: {status.replace('_', ' ')}",
                   "occurred_at": when, "href": f"/adminmeadi/deliveries/{identifier}"}
                  for status, when, identifier, reference in delivery_rows)
    customer_rows = session.exec(select(Customer.account_id, Customer.created_at)
                                 .where(Customer.registration_date_known,
                                        Customer.created_at >= start_at)
                                 .order_by(col(Customer.created_at).desc(),
                                           col(Customer.account_id).desc()).limit(8)).all()
    events.extend({"kind": "customer", "title": "New customer registration",
                   "occurred_at": when, "href": "/adminmeadi/customers"}
                  for _identifier, when in customer_rows)
    return sorted(events, key=lambda item: item["occurred_at"].replace(tzinfo=UTC)
                  if item["occurred_at"].tzinfo is None else item["occurred_at"].astimezone(UTC),
                  reverse=True)[:12]


def summary(session: Session, days: int = 7) -> DashboardSummary:
    today = datetime.now(UTC).date()
    start = today - timedelta(days=days - 1)
    start_at = datetime.combine(start, time.min, tzinfo=UTC)
    book_row = session.exec(select(func.count(Book.id),
        func.sum(case((Book.is_active, 1), else_=0)),
        func.sum(case((Book.stock_quantity > 0, case((Book.stock_quantity <= Book.low_stock_threshold, 1), else_=0)), else_=0)),
        func.sum(case((Book.stock_quantity == 0, 1), else_=0)))).one()
    books = {"total": book_row[0], "active": book_row[1] or 0,
             "low_stock": book_row[2] or 0, "out_of_stock": book_row[3] or 0}
    customers = _status_counts(session, Customer, CUSTOMER_STATUSES)
    orders = _status_counts(session, Order, ORDER_STATUSES)
    payment_counts = _status_counts(session, Payment, PAYMENT_STATUSES)
    delivery_counts = _status_counts(session, Delivery, DELIVERY_STATUSES)
    ledger = payments.statistics(session)
    gross = {"UGX": ledger.total_paid_ugx, "USD": ledger.total_paid_usd}
    refunds = {"UGX": ledger.refunded_ugx, "USD": ledger.refunded_usd}
    sales = {"gross_paid": gross, "completed_refunds": refunds,
             "net_sales": {currency: gross[currency] - refunds[currency] for currency in gross},
             "outstanding": _outstanding(session)}
    recent_orders = session.exec(select(Order.id, Order.order_number, Order.customer_name,
        Order.created_at, Order.total_amount, Order.currency, Order.status, Order.payment_status)
        .order_by(col(Order.created_at).desc(), col(Order.id).desc()).limit(8)).all()
    recent_payments = session.exec(select(Payment.id, Payment.reference, Order.order_number,
        Order.customer_name, PaymentMethod.name, Payment.amount, Payment.currency, Payment.status,
        Payment.updated_at).join(Order, Order.id == Payment.order_id)
        .join(PaymentMethod, PaymentMethod.id == Payment.method_id)
        .order_by(col(Payment.updated_at).desc(), col(Payment.id).desc()).limit(8)).all()
    recent_deliveries = session.exec(select(Delivery.id, Delivery.reference, Order.order_number,
        DeliveryProvider.name, Delivery.tracking_number, Delivery.status, Delivery.updated_at)
        .join(Order, Order.id == Delivery.order_id)
        .join(DeliveryProvider, DeliveryProvider.id == Delivery.provider_id)
        .order_by(col(Delivery.updated_at).desc(), col(Delivery.id).desc()).limit(8)).all()
    low = (Book.stock_quantity == 0) | ((Book.stock_quantity > 0) &
                                        (Book.stock_quantity <= Book.low_stock_threshold))
    inventory_alerts = session.exec(select(Book.id, Book.slug, Book.title_en, Book.stock_quantity,
        Book.low_stock_threshold).where(low)
        .order_by(col(Book.stock_quantity), col(Book.id)).limit(8)).all()
    stock_updates = session.exec(select(StockMovement.book_id, Book.title_en,
        StockMovement.new_quantity, StockMovement.change_quantity, StockMovement.created_at)
        .join(Book, Book.id == StockMovement.book_id)
        .order_by(col(StockMovement.created_at).desc(), col(StockMovement.id).desc()).limit(8)).all()
    return DashboardSummary(period_days=days, period_start=start, period_end=today,
        books=books, customers=customers, orders=orders, payments=payment_counts,
        deliveries=delivery_counts, sales=sales, daily_trend=_trend(session, start, today),
        recent_orders=[dict(zip(("id", "order_number", "customer_name", "created_at", "total_amount",
                                 "currency", "status", "payment_status"), row)) for row in recent_orders],
        recent_payments=[dict(zip(("id", "reference", "order_number", "customer_name", "method_name",
                                   "amount", "currency", "status", "updated_at"), row)) for row in recent_payments],
        recent_deliveries=[dict(zip(("id", "reference", "order_number", "provider_name",
                                    "tracking_number", "status", "updated_at"), row)) for row in recent_deliveries],
        inventory_alerts=[dict(book_id=identifier, slug=slug, title_en=title, stock_quantity=quantity,
                               low_stock_threshold=threshold, status="out_of_stock" if quantity == 0 else "low_stock")
                          for identifier, slug, title, quantity, threshold in inventory_alerts],
        recent_stock_updates=[dict(zip(("book_id", "title_en", "new_quantity", "change_quantity", "created_at"), row))
                              for row in stock_updates],
        recent_activity=_recent_activity(session, start_at))
