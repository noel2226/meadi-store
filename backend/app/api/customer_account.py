"""Customer access to their own profile and saved addresses."""

from apiflask import APIBlueprint, abort
from flask import request
from pydantic import BaseModel, ConfigDict, Field, MISSING, SecretStr
from sqlalchemy import delete
from sqlmodel import col
from werkzeug.security import check_password_hash

from app.core.auth import CustomerPassword, bearer_auth, hash_password
from app.core.auth import CSRF_COOKIE_NAME, SESSION_COOKIE_NAME
from app.api.auth import csrf_cookie_parameters, session_cookie_parameters
from app.core.database import get_session
from app.models.identity import AccessSession, Account
from app.schemas.customer import AddressInput, AddressRead, AddressUpdate, CustomerDetail, Name, Phone
from app.services import customers
from app.services import cart as carts
from app.schemas.checkout import (CheckoutCreate, CheckoutOptions, CustomerDelivery,
                                  CustomerOrderRead, CustomerOrderSummary)
from app.services import checkout
from app.services.orders import OrderError


customer_account_bp = APIBlueprint("customer_account", __name__, tag="Customer account")


@customer_account_bp.before_request
@customer_account_bp.auth_required(bearer_auth, roles=["customer"])
def require_customer():
    if request.method in {"POST", "PATCH"} and not request.is_json:
        abort(415, "Use Content-Type: application/json")


@customer_account_bp.after_request
def prevent_caching(response):
    response.cache_control.no_store = True
    if request.endpoint == "customer_account.change_password" and response.status_code == 204:
        response.delete_cookie(SESSION_COOKIE_NAME, **session_cookie_parameters())
        response.delete_cookie(CSRF_COOKIE_NAME, **csrf_cookie_parameters())
    return response


def own_id():
    return bearer_auth.current_user.account_id


class ProfileUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    first_name: Name | MISSING = MISSING
    last_name: Name | MISSING = MISSING
    phone: Phone | None | MISSING = MISSING


class PasswordChange(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    current_password: SecretStr = Field(min_length=1)
    new_password: CustomerPassword


class CartAdd(BaseModel):
    model_config = ConfigDict(extra="forbid")
    book_id: int = Field(gt=0)
    quantity: int = Field(ge=1, le=2147483647)


class CartQuantity(BaseModel):
    model_config = ConfigDict(extra="forbid")
    quantity: int = Field(ge=1, le=2147483647)


class CartCurrency(BaseModel):
    model_config = ConfigDict(extra="forbid")
    currency: str = Field(pattern="^(UGX|USD)$")


class GuestItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    book_id: int = Field(gt=0)
    quantity: int = Field(ge=1, le=2147483647)


class CartMerge(BaseModel):
    model_config = ConfigDict(extra="forbid")
    currency: str = Field(pattern="^(UGX|USD)$")
    merge_id: str = Field(pattern="^[a-zA-Z0-9_-]{16,64}$")
    items: list[GuestItem] = Field(max_length=100)


class CheckoutCurrency(BaseModel):
    currency: str = Field(pattern="^(UGX|USD)$")


@customer_account_bp.get("/customer/me")
@customer_account_bp.output(CustomerDetail)
def profile():
    result = customers.get_customer(get_session(), own_id())
    if result is None:
        abort(401, "Authentication required")
    return result


@customer_account_bp.patch("/customer/me")
@customer_account_bp.input(ProfileUpdate)
@customer_account_bp.output(CustomerDetail)
def update_profile(json_data: ProfileUpdate):
    result = customers.update_customer(get_session(), own_id(), json_data.model_dump(exclude_unset=True))
    if result is None:
        abort(401, "Authentication required")
    return result


@customer_account_bp.post("/customer/me/password")
@customer_account_bp.input(PasswordChange)
@customer_account_bp.output({}, status_code=204)
def change_password(json_data: PasswordChange):
    session = get_session()
    account = session.get(Account, own_id(), with_for_update=True)
    if account is None or not check_password_hash(account.password_hash,
                                                   json_data.current_password.get_secret_value()):
        abort(400, "Current password is incorrect.")
    account.password_hash = hash_password(json_data.new_password.get_secret_value())
    account.failed_attempts = 0
    account.locked_until = None
    session.execute(delete(AccessSession).where(col(AccessSession.account_id) == account.id))
    session.commit()
    return {}


@customer_account_bp.get("/customer/me/addresses")
@customer_account_bp.output(list[AddressRead])
def addresses():
    profile_data = customers.get_customer(get_session(), own_id())
    if profile_data is None:
        abort(401, "Authentication required")
    return profile_data.addresses


@customer_account_bp.post("/customer/me/addresses")
@customer_account_bp.input(AddressInput)
@customer_account_bp.output(AddressRead, status_code=201)
def add_address(json_data: AddressInput):
    record = customers.add_address(get_session(), own_id(), json_data.model_dump())
    if record is None:
        abort(401, "Authentication required")
    return AddressRead.model_validate(record, from_attributes=True)


@customer_account_bp.patch("/customer/me/addresses/<int:address_id>")
@customer_account_bp.input(AddressUpdate)
@customer_account_bp.output(AddressRead)
def update_address(address_id: int, json_data: AddressUpdate):
    record = customers.edit_address(get_session(), own_id(), address_id,
                                    json_data.model_dump(exclude_unset=True))
    if record is None:
        abort(404, "Address not found")
    return AddressRead.model_validate(record, from_attributes=True)


@customer_account_bp.delete("/customer/me/addresses/<int:address_id>")
@customer_account_bp.output({}, status_code=204)
def delete_address(address_id: int):
    if not customers.delete_address(get_session(), own_id(), address_id):
        abort(404, "Address not found")
    return {}


@customer_account_bp.get("/customer/cart")
def get_cart():
    return cart_call(lambda: carts.get_cart(get_session(), own_id()))


@customer_account_bp.post("/customer/cart/items")
@customer_account_bp.input(CartAdd)
def add_cart_item(json_data: CartAdd):
    return cart_call(lambda: carts.add_item(get_session(), own_id(), json_data.book_id, json_data.quantity))


@customer_account_bp.patch("/customer/cart/items/<int:item_id>")
@customer_account_bp.input(CartQuantity)
def update_cart_item(item_id: int, json_data: CartQuantity):
    return cart_call(lambda: carts.update_item(get_session(), own_id(), item_id, json_data.quantity))


@customer_account_bp.delete("/customer/cart/items/<int:item_id>")
def remove_cart_item(item_id: int):
    return cart_call(lambda: carts.remove_item(get_session(), own_id(), item_id))


@customer_account_bp.delete("/customer/cart")
def clear_customer_cart():
    return carts.clear_cart(get_session(), own_id())


@customer_account_bp.patch("/customer/cart/currency")
@customer_account_bp.input(CartCurrency)
def change_cart_currency(json_data: CartCurrency):
    return cart_call(lambda: carts.set_currency(get_session(), own_id(), json_data.currency))


@customer_account_bp.post("/customer/cart/merge")
@customer_account_bp.input(CartMerge)
def merge_cart(json_data: CartMerge):
    return cart_call(lambda: carts.merge(get_session(), own_id(),
        [item.model_dump() for item in json_data.items], json_data.currency, json_data.merge_id))


@customer_account_bp.get("/customer/checkout/options")
@customer_account_bp.input(CheckoutCurrency, location="query")
@customer_account_bp.output(CheckoutOptions)
def checkout_options(query_data: CheckoutCurrency):
    return checkout_call(lambda: checkout.get_options(get_session(), query_data.currency))


@customer_account_bp.post("/customer/orders")
@customer_account_bp.input(CheckoutCreate)
@customer_account_bp.output(CustomerOrderRead)
def place_customer_order(json_data: CheckoutCreate):
    return checkout_call(lambda: checkout.place_order(get_session(), own_id(), json_data))


@customer_account_bp.get("/customer/orders")
@customer_account_bp.output(list[CustomerOrderSummary])
def customer_orders():
    return checkout.list_customer_orders(get_session(), own_id())


@customer_account_bp.get("/customer/orders/<string:order_number>")
@customer_account_bp.output(CustomerOrderRead)
def customer_order(order_number: str):
    result = checkout.get_customer_order(get_session(), own_id(), order_number)
    if result is None:
        abort(404, "Order not found")
    return result


@customer_account_bp.get("/customer/orders/<string:order_number>/tracking")
@customer_account_bp.output(CustomerDelivery)
def customer_order_tracking(order_number: str):
    result = checkout.get_customer_order(get_session(), own_id(), order_number)
    if result is None or result.delivery is None:
        abort(404, "Delivery tracking not found")
    return result.delivery


@customer_account_bp.post("/customer/orders/<string:order_number>/cancel")
@customer_account_bp.output(CustomerOrderRead)
def cancel_customer_order(order_number: str):
    return checkout_call(lambda: checkout.cancel_customer_order(get_session(), own_id(), order_number))


def cart_call(action):
    try:
        return action()
    except carts.CartError as error:
        get_session().rollback()
        abort(error.status, str(error))


def checkout_call(action):
    try:
        return action()
    except (checkout.CheckoutError, OrderError) as error:
        get_session().rollback()
        abort(error.status, str(error))
