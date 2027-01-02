"""Administrator-only delivery and provider management."""

from apiflask import APIBlueprint, abort
from flask import request

from app.core.auth import bearer_auth
from app.core.database import get_session
from app.schemas.delivery import (DeliveryCreate, DeliveryPage, DeliveryQuery, DeliveryRead,
                                  DeliveryStatusUpdate, DeliveryUpdate, ProviderCreate,
                                  ProviderDeleteResult, ProviderRead, ProviderUpdate)
from app.services import deliveries

deliveries_bp = APIBlueprint("delivery_admin", __name__, tag="Delivery management")


@deliveries_bp.before_request
@deliveries_bp.auth_required(bearer_auth, roles=["admin"])
def require_admin():
    if request.method in {"POST", "PATCH"} and not request.is_json:
        abort(415, "Use Content-Type: application/json")


@deliveries_bp.after_request
def no_delivery_cache(response):
    response.cache_control.no_store = True
    return response


def _run(operation):
    try:
        return operation()
    except deliveries.DeliveryError as error:
        abort(error.status, error.message)


@deliveries_bp.get("/admin/delivery-providers")
@deliveries_bp.output(list[ProviderRead])
def list_providers():
    return deliveries.list_providers(get_session())


@deliveries_bp.post("/admin/delivery-providers")
@deliveries_bp.input(ProviderCreate)
@deliveries_bp.output(ProviderRead, status_code=201)
def create_provider(json_data: ProviderCreate):
    return _run(lambda: deliveries.create_provider(get_session(), json_data))


@deliveries_bp.patch("/admin/delivery-providers/<int:provider_id>")
@deliveries_bp.input(ProviderUpdate)
@deliveries_bp.output(ProviderRead)
def update_provider(provider_id: int, json_data: ProviderUpdate):
    result = _run(lambda: deliveries.update_provider(get_session(), provider_id,
                                                     json_data.model_dump(exclude_unset=True, mode="json")))
    if result is None:
        abort(404, "Delivery provider not found")
    return result


@deliveries_bp.delete("/admin/delivery-providers/<int:provider_id>")
@deliveries_bp.output(ProviderDeleteResult)
def delete_provider(provider_id: int):
    result = _run(lambda: deliveries.delete_provider(get_session(), provider_id))
    if result is None:
        abort(404, "Delivery provider not found")
    return result


@deliveries_bp.get("/admin/deliveries")
@deliveries_bp.input(DeliveryQuery, location="query")
@deliveries_bp.output(DeliveryPage)
def list_deliveries(query_data: DeliveryQuery):
    return deliveries.list_deliveries(get_session(), query_data)


@deliveries_bp.get("/admin/deliveries/<int:delivery_id>")
@deliveries_bp.output(DeliveryRead)
def get_delivery(delivery_id: int):
    result = deliveries.get_delivery(get_session(), delivery_id)
    if result is None:
        abort(404, "Delivery not found")
    return result


@deliveries_bp.post("/admin/deliveries")
@deliveries_bp.input(DeliveryCreate)
@deliveries_bp.output(DeliveryRead, status_code=201)
def create_delivery(json_data: DeliveryCreate):
    return _run(lambda: deliveries.create_delivery(get_session(), json_data,
                                                   bearer_auth.current_user.account_id))


@deliveries_bp.patch("/admin/deliveries/<int:delivery_id>")
@deliveries_bp.input(DeliveryUpdate)
@deliveries_bp.output(DeliveryRead)
def update_delivery(delivery_id: int, json_data: DeliveryUpdate):
    return _run(lambda: deliveries.update_delivery(get_session(), delivery_id,
                                                   json_data.model_dump(exclude_unset=True),
                                                   bearer_auth.current_user.account_id))


@deliveries_bp.patch("/admin/deliveries/<int:delivery_id>/status")
@deliveries_bp.input(DeliveryStatusUpdate)
@deliveries_bp.output(DeliveryRead)
def change_status(delivery_id: int, json_data: DeliveryStatusUpdate):
    return _run(lambda: deliveries.change_status(get_session(), delivery_id,
                                                 json_data.status, json_data.reason,
                                                 bearer_auth.current_user.account_id))
