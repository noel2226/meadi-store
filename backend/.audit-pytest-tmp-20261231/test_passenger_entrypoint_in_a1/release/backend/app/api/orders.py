"""Administrator-only order management routes."""

from apiflask import APIBlueprint, abort
from flask import request

from app.core.auth import bearer_auth
from app.core.database import get_session
from app.schemas.order import OrderCreate, OrderPage, OrderQuery, OrderRead, OrderStatusUpdate, OrderUpdate
from app.services import orders

orders_bp = APIBlueprint("order_admin", __name__, tag="Order management")


@orders_bp.before_request
@orders_bp.auth_required(bearer_auth, roles=["admin"])
def require_admin():
    if request.method in {"POST", "PATCH"} and not request.is_json:
        abort(415, "Use Content-Type: application/json")


@orders_bp.after_request
def no_order_cache(response):
    response.cache_control.no_store = True
    return response


def _or_abort(operation):
    try:
        return operation()
    except orders.OrderError as error:
        abort(error.status, error.message)


@orders_bp.get("/admin/orders")
@orders_bp.input(OrderQuery, location="query")
@orders_bp.output(OrderPage)
def list_orders(query_data: OrderQuery):
    return orders.list_orders(get_session(), query_data)


@orders_bp.get("/admin/orders/<int:order_id>")
@orders_bp.output(OrderRead)
def get_order(order_id: int):
    result = orders.get_order(get_session(), order_id)
    if result is None:
        abort(404, "Order not found")
    return result


@orders_bp.post("/admin/orders")
@orders_bp.input(OrderCreate)
@orders_bp.output(OrderRead, status_code=201)
def create_order(json_data: OrderCreate):
    return _or_abort(lambda: orders.create_order(get_session(), json_data))


@orders_bp.patch("/admin/orders/<int:order_id>")
@orders_bp.input(OrderUpdate)
@orders_bp.output(OrderRead)
def update_order(order_id: int, json_data: OrderUpdate):
    result = _or_abort(lambda: orders.update_order(get_session(), order_id, json_data.model_dump(exclude_unset=True)))
    if result is None:
        abort(404, "Order not found")
    return result


@orders_bp.patch("/admin/orders/<int:order_id>/status")
@orders_bp.input(OrderStatusUpdate)
@orders_bp.output(OrderRead)
def change_status(order_id: int, json_data: OrderStatusUpdate):
    result = _or_abort(lambda: orders.change_status(get_session(), order_id, json_data.status,
                                                    bearer_auth.current_user.account_id))
    if result is None:
        abort(404, "Order not found")
    return result
