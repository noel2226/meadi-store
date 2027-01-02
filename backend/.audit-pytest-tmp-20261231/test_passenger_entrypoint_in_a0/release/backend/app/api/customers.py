"""Administrator-only customer and address management."""

from apiflask import APIBlueprint, abort
from flask import request

from app.core.auth import bearer_auth
from app.core.database import get_session
from app.schemas.customer import (AddressInput, AddressRead, AddressUpdate, CustomerCreate,
                                  CustomerDetail, CustomerPage, CustomerQuery, CustomerUpdate, StatusUpdate)
from app.services import customers

customers_bp = APIBlueprint("customer_admin", __name__, tag="Customer management")


@customers_bp.before_request
@customers_bp.auth_required(bearer_auth, roles=["admin"])
def require_admin():
    if request.method in {"POST", "PATCH"} and not request.is_json:
        abort(415, "Use Content-Type: application/json")


@customers_bp.after_request
def no_customer_cache(response):
    response.cache_control.no_store = True
    return response


@customers_bp.get("/admin/customers")
@customers_bp.input(CustomerQuery, location="query")
@customers_bp.output(CustomerPage)
def list_customers(query_data: CustomerQuery):
    return customers.list_customers(get_session(), search=query_data.search, status=query_data.status,
                                    page=query_data.page, per_page=query_data.per_page)


@customers_bp.get("/admin/customers/<int:customer_id>")
@customers_bp.output(CustomerDetail)
def get_customer(customer_id: int):
    result = customers.get_customer(get_session(), customer_id)
    if result is None:
        abort(404, "Customer not found")
    return result


@customers_bp.post("/admin/customers")
@customers_bp.input(CustomerCreate)
@customers_bp.output(CustomerDetail, status_code=201)
def create_customer(json_data: CustomerCreate):
    try:
        return customers.create_customer(get_session(), json_data)
    except customers.DuplicateEmailError:
        abort(409, "Email is already in use")


@customers_bp.patch("/admin/customers/<int:customer_id>")
@customers_bp.input(CustomerUpdate)
@customers_bp.output(CustomerDetail)
def update_customer(customer_id: int, json_data: CustomerUpdate):
    try:
        result = customers.update_customer(get_session(), customer_id, json_data.model_dump(exclude_unset=True))
    except customers.DuplicateEmailError:
        abort(409, "Email is already in use")
    if result is None:
        abort(404, "Customer not found")
    return result


@customers_bp.patch("/admin/customers/<int:customer_id>/status")
@customers_bp.input(StatusUpdate)
@customers_bp.output(CustomerDetail)
def set_customer_status(customer_id: int, json_data: StatusUpdate):
    result = customers.set_status(get_session(), customer_id, json_data.status)
    if result is None:
        abort(404, "Customer not found")
    return result


@customers_bp.get("/admin/customers/<int:customer_id>/addresses")
@customers_bp.output(list[AddressRead])
def list_addresses(customer_id: int):
    result = customers.get_customer(get_session(), customer_id)
    if result is None:
        abort(404, "Customer not found")
    return result.addresses


@customers_bp.post("/admin/customers/<int:customer_id>/addresses")
@customers_bp.input(AddressInput)
@customers_bp.output(AddressRead, status_code=201)
def add_address(customer_id: int, json_data: AddressInput):
    result = customers.add_address(get_session(), customer_id, json_data.model_dump())
    if result is None:
        abort(404, "Customer not found")
    return AddressRead.model_validate(result, from_attributes=True)


@customers_bp.patch("/admin/customers/<int:customer_id>/addresses/<int:address_id>")
@customers_bp.input(AddressUpdate)
@customers_bp.output(AddressRead)
def edit_address(customer_id: int, address_id: int, json_data: AddressUpdate):
    result = customers.edit_address(get_session(), customer_id, address_id,
                                    json_data.model_dump(exclude_unset=True))
    if result is None:
        abort(404, "Address not found")
    return AddressRead.model_validate(result, from_attributes=True)


@customers_bp.delete("/admin/customers/<int:customer_id>/addresses/<int:address_id>")
@customers_bp.output({}, status_code=204)
def delete_address(customer_id: int, address_id: int):
    if not customers.delete_address(get_session(), customer_id, address_id):
        abort(404, "Address not found")
    return {}
