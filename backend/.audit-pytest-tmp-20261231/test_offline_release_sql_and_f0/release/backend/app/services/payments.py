"""Manual payment ledger, verification, refunds, and order balance accounting."""

import secrets
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from functools import wraps

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, col, or_, select

from app.models.order import Order
from app.models.payment import Payment, PaymentMethod, PaymentRefund, PaymentStatusHistory
from app.schemas.payment import (HistoryRead, MethodRead, OrderPaymentTotals, PaymentPage,
                                 PaymentRead, PaymentStats, PaymentSummary, RefundPage, RefundRead)


class PaymentError(Exception):
    def __init__(self, message: str, status: int = 422):
        self.message = message
        self.status = status
        super().__init__(message)


def atomic(operation):
    @wraps(operation)
    def wrapped(session: Session, *args, **kwargs):
        try:
            return operation(session, *args, **kwargs)
        except Exception:
            session.rollback()
            raise
    return wrapped


def _new_reference(prefix: str) -> str:
    return f"{prefix}-{datetime.now(UTC):%Y%m%d}-{secrets.token_hex(8).upper()}"


def _money(value) -> Decimal:
    return Decimal(str(value or 0)).quantize(Decimal("0.01"))


def _locked_order(session: Session, order_id: int) -> Order:
    order = session.exec(select(Order).where(Order.id == order_id).with_for_update()).one_or_none()
    if order is None:
        raise PaymentError("Order not found", 404)
    return order


def _locked_payment_and_order(session: Session, payment_id: int) -> tuple[Payment, Order]:
    order_id = session.exec(select(Payment.order_id).where(Payment.id == payment_id)).one_or_none()
    if order_id is None:
        raise PaymentError("Payment not found", 404)
    order = _locked_order(session, order_id)
    payment = session.exec(select(Payment).where(Payment.id == payment_id).with_for_update()).one()
    return payment, order


def _refund_sum(session: Session, payment_id: int, statuses: tuple[str, ...]) -> Decimal:
    amount = session.exec(select(func.sum(PaymentRefund.amount)).where(
        PaymentRefund.payment_id == payment_id, col(PaymentRefund.status).in_(statuses))).one()
    return _money(amount)


def order_totals(session: Session, order: Order) -> OrderPaymentTotals:
    gross = _money(session.exec(select(func.sum(Payment.amount)).where(
        Payment.order_id == order.id, col(Payment.paid_at).is_not(None))).one())
    refunds = _money(session.exec(select(func.sum(PaymentRefund.amount))
        .join(Payment, Payment.id == PaymentRefund.payment_id)
        .where(Payment.order_id == order.id, PaymentRefund.status == "completed")).one())
    net = gross - refunds
    return OrderPaymentTotals(order_id=order.id, currency=order.currency, order_total=order.total_amount,
                              gross_paid=gross, refunded=refunds, net_paid=net,
                              outstanding=max(Decimal("0.00"), order.total_amount - net))


def sync_order_status(session: Session, order: Order) -> OrderPaymentTotals:
    """Recalculate the order status while the caller holds its row lock."""
    totals = order_totals(session, order)
    if totals.gross_paid == 0:
        awaiting = session.exec(select(func.count(Payment.id)).where(
            Payment.order_id == order.id, col(Payment.status).in_(("pending", "processing")))).one()
        failed = session.exec(select(func.count(Payment.id)).where(
            Payment.order_id == order.id, Payment.status == "failed")).one()
        status = "pending" if awaiting else "failed" if failed else "unpaid"
    elif totals.refunded == totals.gross_paid:
        status = "refunded"
    elif totals.refunded > 0:
        status = "partially_refunded"
    elif totals.outstanding == 0:
        status = "paid"
    else:
        status = "pending"  # A partially paid order still has an outstanding balance.
    order.payment_status = status
    order.updated_at = datetime.now(UTC)
    session.add(order)
    return totals


def _history(session: Session, payment: Payment, previous: str | None,
             new_status: str, admin_id: int, reason: str | None) -> None:
    session.add(PaymentStatusHistory(payment_id=payment.id, previous_status=previous,
                                     new_status=new_status, changed_by=admin_id, reason=reason))


def list_methods(session: Session) -> list[MethodRead]:
    methods = session.exec(select(PaymentMethod).order_by(col(PaymentMethod.display_order), col(PaymentMethod.id))).all()
    return [MethodRead.model_validate(method, from_attributes=True) for method in methods]


@atomic
def create_method(session: Session, data) -> MethodRead:
    method = PaymentMethod(**data.model_dump())
    session.add(method)
    try:
        session.commit()
    except IntegrityError as error:
        raise PaymentError("Payment method code already exists", 409) from error
    session.refresh(method)
    return MethodRead.model_validate(method, from_attributes=True)


@atomic
def update_method(session: Session, method_id: int, changes: dict) -> MethodRead | None:
    method = session.exec(select(PaymentMethod).where(PaymentMethod.id == method_id).with_for_update()).one_or_none()
    if method is None:
        return None
    for key, value in changes.items():
        setattr(method, key, value)
    method.updated_at = datetime.now(UTC)
    session.add(method)
    session.commit()
    return MethodRead.model_validate(method, from_attributes=True)


@atomic
def create_payment(session: Session, data, admin_id: int) -> PaymentRead:
    order = _locked_order(session, data.order_id)
    if order.status == "cancelled":
        raise PaymentError("Cannot record a payment for a cancelled order", 409)
    method = session.exec(select(PaymentMethod).where(PaymentMethod.id == data.method_id)
                          .with_for_update()).one_or_none()
    if method is None:
        raise PaymentError("Payment method not found", 404)
    if not method.is_enabled:
        raise PaymentError("Payment method is disabled", 409)
    if data.currency != order.currency:
        raise PaymentError("Payment currency must match the order", 422)
    if data.amount > order_totals(session, order).outstanding:
        raise PaymentError("Payment exceeds the outstanding order balance", 409)
    payment = Payment(reference=_new_reference("PAY"), order_id=order.id, method_id=method.id,
                      amount=data.amount, currency=data.currency, status="pending", source="manual",
                      provider_transaction_reference=data.provider_transaction_reference,
                      notes=data.notes, recorded_by=admin_id)
    session.add(payment)
    try:
        session.flush()
    except IntegrityError as error:
        raise PaymentError("Transaction reference is already recorded", 409) from error
    _history(session, payment, None, "pending", admin_id, "Manual payment recorded; verification pending")
    sync_order_status(session, order)
    session.commit()
    return get_payment(session, payment.id)


def _payment_read(session: Session, payment: Payment) -> PaymentRead:
    order = session.get(Order, payment.order_id)
    method = session.get(PaymentMethod, payment.method_id)
    history = session.exec(select(PaymentStatusHistory).where(PaymentStatusHistory.payment_id == payment.id)
                           .order_by(col(PaymentStatusHistory.id))).all()
    refunds = session.exec(select(PaymentRefund).where(PaymentRefund.payment_id == payment.id)
                           .order_by(col(PaymentRefund.id))).all()
    totals = order_totals(session, order)
    refundable = payment.amount - sum((refund.amount for refund in refunds
                                       if refund.status in {"pending", "completed"}), Decimal("0.00"))
    return PaymentRead(id=payment.id, reference=payment.reference, order_id=order.id,
                       order_number=order.order_number, customer_name=order.customer_name,
                       customer_email=order.customer_email, customer_phone=order.customer_phone,
                       method_id=method.id, method_name=method.name,
                       amount=payment.amount, currency=payment.currency, status=payment.status,
                       source=payment.source, provider_transaction_reference=payment.provider_transaction_reference,
                       notes=payment.notes, verification_notes=payment.verification_notes,
                       recorded_by=payment.recorded_by, verified_by=payment.verified_by,
                       created_at=payment.created_at, updated_at=payment.updated_at,
                       paid_at=payment.paid_at, verified_at=payment.verified_at,
                       order_total=order.total_amount, order_payment_status=order.payment_status,
                       order_balance=totals.outstanding,
                       refundable_amount=max(Decimal("0.00"), refundable) if payment.paid_at else Decimal("0.00"),
                       history=[HistoryRead.model_validate(row, from_attributes=True) for row in history],
                       refunds=[RefundRead.model_validate(row, from_attributes=True) for row in refunds])


def get_payment(session: Session, payment_id: int) -> PaymentRead | None:
    payment = session.get(Payment, payment_id)
    return _payment_read(session, payment) if payment else None


def list_payments(session: Session, query) -> PaymentPage:
    conditions = []
    if query.order_id:
        conditions.append(Payment.order_id == query.order_id)
    if query.status:
        conditions.append(Payment.status == query.status)
    if query.method_id:
        conditions.append(Payment.method_id == query.method_id)
    if query.currency:
        conditions.append(Payment.currency == query.currency)
    if query.date_from:
        conditions.append(Payment.created_at >= datetime.combine(query.date_from, time.min, tzinfo=UTC))
    if query.date_to and query.date_to != date.max:
        conditions.append(Payment.created_at < datetime.combine(query.date_to + timedelta(days=1), time.min, tzinfo=UTC))
    if query.search and query.search.strip():
        term = query.search.strip()
        conditions.append(or_(col(Payment.reference).icontains(term, autoescape=True),
                              col(Order.order_number).icontains(term, autoescape=True),
                              col(Order.customer_name).icontains(term, autoescape=True),
                              col(Order.customer_email).icontains(term, autoescape=True),
                              col(Payment.provider_transaction_reference).icontains(term, autoescape=True)))
    base = (select(Payment, Order.order_number, Order.customer_name, PaymentMethod.name)
            .join(Order, Order.id == Payment.order_id)
            .join(PaymentMethod, PaymentMethod.id == Payment.method_id).where(*conditions))
    total = session.exec(select(func.count()).select_from(base.subquery())).one()
    rows = session.exec(base.order_by(col(Payment.created_at).desc(), col(Payment.id).desc())
                        .offset((query.page - 1) * query.per_page).limit(query.per_page)).all()
    return PaymentPage(items=[PaymentSummary(id=payment.id, reference=payment.reference,
        order_id=payment.order_id, order_number=order_number, customer_name=customer_name,
        method_id=payment.method_id, method_name=method_name, amount=payment.amount,
        currency=payment.currency, status=payment.status,
        provider_transaction_reference=payment.provider_transaction_reference,
        created_at=payment.created_at) for payment, order_number, customer_name, method_name in rows],
        total=total, page=query.page, per_page=query.per_page)


@atomic
def verify_manual_payment(session: Session, payment_id: int, data, admin_id: int) -> PaymentRead:
    payment, order = _locked_payment_and_order(session, payment_id)
    if payment.source != "manual" or payment.status not in {"pending", "processing"}:
        raise PaymentError("This payment cannot be verified again", 409)
    if order.status == "cancelled":
        raise PaymentError("Cannot verify payment for a cancelled order", 409)
    method = session.get(PaymentMethod, payment.method_id)
    reference = data.provider_transaction_reference or payment.provider_transaction_reference
    if method.method_type != "cash_on_delivery" and not reference:
        raise PaymentError("A transaction reference is required to verify this manual payment", 422)
    if payment.amount > order_totals(session, order).outstanding:
        raise PaymentError("Payment exceeds the remaining balance", 409)
    previous = payment.status
    payment.status = "paid"
    payment.provider_transaction_reference = reference
    payment.verification_notes = data.verification_notes
    payment.verified_by = admin_id
    payment.verified_at = payment.paid_at = payment.updated_at = datetime.now(UTC)
    session.add(payment)
    _history(session, payment, previous, "paid", admin_id, data.verification_notes)
    try:
        session.flush()
    except IntegrityError as error:
        raise PaymentError("Transaction reference is already recorded", 409) from error
    sync_order_status(session, order)
    session.commit()
    return get_payment(session, payment.id)


@atomic
def change_payment_status(session: Session, payment_id: int, status: str,
                          reason: str, admin_id: int) -> PaymentRead:
    payment, order = _locked_payment_and_order(session, payment_id)
    allowed = {"pending": {"processing", "failed", "cancelled"},
               "processing": {"failed", "cancelled"}}
    if status not in allowed.get(payment.status, set()):
        raise PaymentError("Invalid payment status transition", 409)
    previous = payment.status
    payment.status = status
    payment.updated_at = datetime.now(UTC)
    session.add(payment)
    _history(session, payment, previous, status, admin_id, reason)
    session.flush()
    sync_order_status(session, order)
    session.commit()
    return get_payment(session, payment.id)


@atomic
def create_refund(session: Session, payment_id: int, data, admin_id: int) -> RefundRead:
    payment, _order = _locked_payment_and_order(session, payment_id)
    if payment.status not in {"paid", "partially_refunded"}:
        raise PaymentError("Only verified payments can be refunded", 409)
    if data.currency != payment.currency:
        raise PaymentError("Refund currency must match the payment", 422)
    held = _refund_sum(session, payment_id, ("pending", "completed"))
    if data.amount > payment.amount - held:
        raise PaymentError("Refund exceeds the remaining paid amount", 409)
    if data.provider_refund_reference and session.exec(select(PaymentRefund.id).where(
        PaymentRefund.payment_id == payment_id,
        PaymentRefund.provider_refund_reference == data.provider_refund_reference,
        col(PaymentRefund.status).in_(("pending", "completed")))).first() is not None:
        raise PaymentError("Refund transaction reference is already recorded", 409)
    refund = PaymentRefund(payment_id=payment_id, reference=_new_reference("REF"),
                           amount=data.amount, currency=payment.currency, reason=data.reason,
                           status="pending", provider_refund_reference=data.provider_refund_reference,
                           recorded_by=admin_id)
    session.add(refund)
    session.commit()
    session.refresh(refund)
    return RefundRead.model_validate(refund, from_attributes=True)


@atomic
def verify_refund(session: Session, refund_id: int, data, admin_id: int) -> RefundRead:
    payment_id = session.exec(select(PaymentRefund.payment_id).where(PaymentRefund.id == refund_id)).one_or_none()
    if payment_id is None:
        raise PaymentError("Refund not found", 404)
    payment, order = _locked_payment_and_order(session, payment_id)
    refund = session.exec(select(PaymentRefund).where(PaymentRefund.id == refund_id).with_for_update()).one()
    if refund.status != "pending" or payment.status not in {"paid", "partially_refunded"}:
        raise PaymentError("This refund cannot be completed again", 409)
    method = session.get(PaymentMethod, payment.method_id)
    reference = data.provider_refund_reference or refund.provider_refund_reference
    if method.method_type != "cash_on_delivery" and not reference:
        raise PaymentError("A refund transaction reference is required for manual verification", 422)
    if reference and session.exec(select(PaymentRefund.id).where(
        PaymentRefund.payment_id == payment.id, PaymentRefund.id != refund.id,
        PaymentRefund.provider_refund_reference == reference,
        col(PaymentRefund.status).in_(("pending", "completed")))).first() is not None:
        raise PaymentError("Refund transaction reference is already recorded", 409)
    if refund.amount > payment.amount - _refund_sum(session, payment.id, ("completed",)):
        raise PaymentError("Refund exceeds the remaining paid amount", 409)
    refund.status = "completed"
    refund.provider_refund_reference = reference
    refund.verification_notes = data.verification_notes
    refund.verified_by = admin_id
    refund.verified_at = refund.updated_at = datetime.now(UTC)
    session.add(refund)
    session.flush()
    completed = _refund_sum(session, payment.id, ("completed",))
    previous = payment.status
    payment.status = "refunded" if completed == payment.amount else "partially_refunded"
    payment.updated_at = datetime.now(UTC)
    session.add(payment)
    _history(session, payment, previous, payment.status, admin_id, data.verification_notes)
    session.flush()
    sync_order_status(session, order)
    session.commit()
    return RefundRead.model_validate(refund, from_attributes=True)


@atomic
def change_refund_status(session: Session, refund_id: int, status: str,
                         reason: str) -> RefundRead:
    payment_id = session.exec(select(PaymentRefund.payment_id).where(PaymentRefund.id == refund_id)).one_or_none()
    if payment_id is None:
        raise PaymentError("Refund not found", 404)
    _payment, _order = _locked_payment_and_order(session, payment_id)
    refund = session.exec(select(PaymentRefund).where(PaymentRefund.id == refund_id).with_for_update()).one()
    if refund.status != "pending":
        raise PaymentError("Invalid refund status transition", 409)
    refund.status = status
    refund.verification_notes = reason
    refund.updated_at = datetime.now(UTC)
    session.add(refund)
    session.commit()
    return RefundRead.model_validate(refund, from_attributes=True)


def list_refunds(session: Session, *, payment_id: int | None, page: int, per_page: int) -> RefundPage:
    conditions = [PaymentRefund.payment_id == payment_id] if payment_id is not None else []
    total = session.exec(select(func.count(PaymentRefund.id)).where(*conditions)).one()
    records = session.exec(select(PaymentRefund).where(*conditions)
                           .order_by(col(PaymentRefund.created_at).desc(), col(PaymentRefund.id).desc())
                           .offset((page - 1) * per_page).limit(per_page)).all()
    return RefundPage(items=[RefundRead.model_validate(refund, from_attributes=True) for refund in records],
                      total=total, page=page, per_page=per_page)


def statistics(session: Session) -> PaymentStats:
    total = session.exec(select(func.count(Payment.id))).one()
    pending = session.exec(select(func.count(Payment.id)).where(
        col(Payment.status).in_(("pending", "processing")))).one()
    failed = session.exec(select(func.count(Payment.id)).where(Payment.status == "failed")).one()
    paid = dict(session.exec(select(Payment.currency, func.sum(Payment.amount))
                             .where(col(Payment.paid_at).is_not(None)).group_by(Payment.currency)).all())
    refunded = dict(session.exec(select(PaymentRefund.currency, func.sum(PaymentRefund.amount))
                                 .where(PaymentRefund.status == "completed")
                                 .group_by(PaymentRefund.currency)).all())
    return PaymentStats(total_payments=total, pending_payments=pending, failed_payments=failed,
                        total_paid_ugx=_money(paid.get("UGX")), total_paid_usd=_money(paid.get("USD")),
                        refunded_ugx=_money(refunded.get("UGX")), refunded_usd=_money(refunded.get("USD")))
