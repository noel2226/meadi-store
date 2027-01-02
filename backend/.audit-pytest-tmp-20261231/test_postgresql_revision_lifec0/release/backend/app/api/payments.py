"""Administrator payment ledger and manual verification endpoints."""

from apiflask import APIBlueprint, abort
from flask import request
from pydantic import BaseModel, Field

from app.core.auth import bearer_auth
from app.core.database import get_session
from app.models.order import Order
from app.schemas.payment import (HistoryRead, MethodCreate, MethodEnabled, MethodRead, MethodUpdate,
                                 OrderPaymentTotals, PaymentCreate, PaymentPage, PaymentQuery,
                                 PaymentRead, PaymentStats, PaymentStatusChange, PaymentVerify,
                                 RefundCreate, RefundPage, RefundRead, RefundStatusChange, RefundVerify)
from app.services import payments

payments_bp = APIBlueprint("payment_admin", __name__, tag="Payment management")


class RefundQuery(BaseModel):
    payment_id: int | None = Field(default=None, gt=0)
    page: int = Field(default=1, ge=1)
    per_page: int = Field(default=20, ge=1, le=100)


@payments_bp.before_request
@payments_bp.auth_required(bearer_auth, roles=["admin"])
def require_admin():
    if request.method in {"POST", "PATCH"} and not request.is_json:
        abort(415, "Use Content-Type: application/json")


@payments_bp.after_request
def no_payment_cache(response):
    response.cache_control.no_store = True
    return response


def _run(operation):
    try:
        return operation()
    except payments.PaymentError as error:
        abort(error.status, error.message)


@payments_bp.get("/admin/payments/methods")
@payments_bp.output(list[MethodRead])
def list_methods():
    return payments.list_methods(get_session())


@payments_bp.post("/admin/payments/methods")
@payments_bp.input(MethodCreate)
@payments_bp.output(MethodRead, status_code=201)
def create_method(json_data: MethodCreate):
    return _run(lambda: payments.create_method(get_session(), json_data))


@payments_bp.patch("/admin/payments/methods/<int:method_id>")
@payments_bp.input(MethodUpdate)
@payments_bp.output(MethodRead)
def update_method(method_id: int, json_data: MethodUpdate):
    result = _run(lambda: payments.update_method(get_session(), method_id,
                                                  json_data.model_dump(exclude_unset=True)))
    if result is None:
        abort(404, "Payment method not found")
    return result


@payments_bp.patch("/admin/payments/methods/<int:method_id>/enabled")
@payments_bp.input(MethodEnabled)
@payments_bp.output(MethodRead)
def set_method_enabled(method_id: int, json_data: MethodEnabled):
    result = _run(lambda: payments.update_method(get_session(), method_id,
                                                  {"is_enabled": json_data.is_enabled}))
    if result is None:
        abort(404, "Payment method not found")
    return result


@payments_bp.get("/admin/payments/stats")
@payments_bp.output(PaymentStats)
def payment_stats():
    return payments.statistics(get_session())


@payments_bp.get("/admin/payments/refunds")
@payments_bp.input(RefundQuery, location="query")
@payments_bp.output(RefundPage)
def list_refunds(query_data: RefundQuery):
    return payments.list_refunds(get_session(), payment_id=query_data.payment_id,
                                 page=query_data.page, per_page=query_data.per_page)


@payments_bp.post("/admin/payments/refunds/<int:refund_id>/verify")
@payments_bp.input(RefundVerify)
@payments_bp.output(RefundRead)
def verify_refund(refund_id: int, json_data: RefundVerify):
    return _run(lambda: payments.verify_refund(get_session(), refund_id, json_data,
                                               bearer_auth.current_user.account_id))


@payments_bp.patch("/admin/payments/refunds/<int:refund_id>/status")
@payments_bp.input(RefundStatusChange)
@payments_bp.output(RefundRead)
def change_refund_status(refund_id: int, json_data: RefundStatusChange):
    return _run(lambda: payments.change_refund_status(get_session(), refund_id,
                                                      json_data.status, json_data.reason))


@payments_bp.get("/admin/payments")
@payments_bp.input(PaymentQuery, location="query")
@payments_bp.output(PaymentPage)
def list_payments(query_data: PaymentQuery):
    return payments.list_payments(get_session(), query_data)


@payments_bp.post("/admin/payments")
@payments_bp.input(PaymentCreate)
@payments_bp.output(PaymentRead, status_code=201)
def create_payment(json_data: PaymentCreate):
    return _run(lambda: payments.create_payment(get_session(), json_data,
                                                bearer_auth.current_user.account_id))


@payments_bp.get("/admin/payments/<int:payment_id>")
@payments_bp.output(PaymentRead)
def get_payment(payment_id: int):
    result = payments.get_payment(get_session(), payment_id)
    if result is None:
        abort(404, "Payment not found")
    return result


@payments_bp.get("/admin/payments/<int:payment_id>/history")
@payments_bp.output(list[HistoryRead])
def payment_history(payment_id: int):
    result = payments.get_payment(get_session(), payment_id)
    if result is None:
        abort(404, "Payment not found")
    return result.history


@payments_bp.post("/admin/payments/<int:payment_id>/verify")
@payments_bp.input(PaymentVerify)
@payments_bp.output(PaymentRead)
def verify_manual_payment(payment_id: int, json_data: PaymentVerify):
    return _run(lambda: payments.verify_manual_payment(get_session(), payment_id, json_data,
                                                       bearer_auth.current_user.account_id))


@payments_bp.patch("/admin/payments/<int:payment_id>/status")
@payments_bp.input(PaymentStatusChange)
@payments_bp.output(PaymentRead)
def change_payment_status(payment_id: int, json_data: PaymentStatusChange):
    return _run(lambda: payments.change_payment_status(get_session(), payment_id,
                                                       json_data.status, json_data.reason,
                                                       bearer_auth.current_user.account_id))


@payments_bp.post("/admin/payments/<int:payment_id>/refunds")
@payments_bp.input(RefundCreate)
@payments_bp.output(RefundRead, status_code=201)
def create_refund(payment_id: int, json_data: RefundCreate):
    return _run(lambda: payments.create_refund(get_session(), payment_id, json_data,
                                               bearer_auth.current_user.account_id))


@payments_bp.get("/admin/orders/<int:order_id>/payment-totals")
@payments_bp.output(OrderPaymentTotals)
def order_payment_totals(order_id: int):
    order = get_session().get(Order, order_id)
    if order is None:
        abort(404, "Order not found")
    return payments.order_totals(get_session(), order)
