"""Administrator-only inventory and stock movement endpoints."""

from apiflask import APIBlueprint, abort
from flask import request

from app.core.auth import bearer_auth
from app.core.database import get_session
from app.schemas.inventory import (
    InventoryQuery,
    InventoryRow,
    MovementPage,
    MovementQuery,
    StockAdjustment,
    ThresholdUpdate,
)
from app.services import inventory


inventory_bp = APIBlueprint("inventory_admin", __name__, tag="Inventory management")


@inventory_bp.before_request
@inventory_bp.auth_required(bearer_auth, roles=["admin"])
def require_admin():
    if request.method in {"POST", "PATCH"} and not request.is_json:
        abort(415, "Use Content-Type: application/json")


@inventory_bp.after_request
def prevent_admin_caching(response):
    response.cache_control.no_store = True
    return response


@inventory_bp.get("/admin/inventory")
@inventory_bp.input(InventoryQuery, location="query")
@inventory_bp.output(list[InventoryRow])
@inventory_bp.doc(responses=[401, 403, 503])
def list_inventory(query_data: InventoryQuery):
    return inventory.list_inventory(
        get_session(), search=query_data.search, status=query_data.status
    )


@inventory_bp.get("/admin/inventory/movements")
@inventory_bp.input(MovementQuery, location="query")
@inventory_bp.output(MovementPage)
@inventory_bp.doc(responses=[401, 403, 503])
def list_movements(query_data: MovementQuery):
    return inventory.list_movements(
        get_session(),
        book_id=query_data.book_id,
        limit=query_data.limit,
        offset=query_data.offset,
    )


@inventory_bp.get("/admin/inventory/<int:book_id>")
@inventory_bp.output(InventoryRow)
@inventory_bp.doc(responses=[401, 403, 404, 503])
def get_inventory(book_id: int):
    row = inventory.get_inventory(get_session(), book_id)
    if row is None:
        abort(404, "Book inventory not found")
    return row


@inventory_bp.post("/admin/inventory/<int:book_id>/adjust")
@inventory_bp.input(StockAdjustment)
@inventory_bp.output(InventoryRow)
@inventory_bp.doc(responses=[401, 403, 404, 409, 415, 503])
def adjust_stock(book_id: int, json_data: StockAdjustment):
    try:
        row = inventory.adjust_stock(
            get_session(),
            book_id,
            admin_id=bearer_auth.current_user.account_id,
            action=json_data.action,
            quantity=json_data.quantity,
            reason=json_data.reason,
            notes=json_data.notes,
        )
    except inventory.StockConflictError as error:
        abort(409, str(error))
    if row is None:
        abort(404, "Book inventory not found")
    return row


@inventory_bp.patch("/admin/inventory/<int:book_id>/threshold")
@inventory_bp.input(ThresholdUpdate)
@inventory_bp.output(InventoryRow)
@inventory_bp.doc(responses=[401, 403, 404, 415, 503])
def update_threshold(book_id: int, json_data: ThresholdUpdate):
    row = inventory.set_threshold(
        get_session(), book_id, json_data.low_stock_threshold
    )
    if row is None:
        abort(404, "Book inventory not found")
    return row
