"""End-to-end customer checkout contract and transaction tests."""
from werkzeug.http import parse_cookie

import pytest
from sqlmodel import Session, select

from app.core.auth import issue_csrf_token
from app.models.customer import Customer, CustomerAddress
from app.models.delivery import Delivery
from app.models.identity import Account
from app.models.order import Order
from app.models.payment import Payment, PaymentMethod
from app.models.inventory import StockMovement


@pytest.fixture
def book():
    return {"slug": "checkout-stories", "title_en": "Checkout Stories", "title_ti": "ዛንታታት",
        "author_en": "Reader", "author_ti": "ደራሲ", "description_en": "Stories.",
        "description_ti": "መግለጺ።", "book_format": "physical", "category": "fiction",
        "price_ugx": "10000.00", "price_usd": "5.00", "stock_quantity": 4,
        "cover_image_url": "https://example.org/cover.jpg"}


def seed_customer(client, provision_user, engine, email):
    password, token = provision_user(client, email, "customer")
    with Session(engine) as session:
        account = session.exec(select(Account).where(Account.email == email)).one()
        session.add(Customer(account_id=account.id, first_name="Checkout", last_name="Reader", phone="+256 700 123456"))
        session.commit()
        account_id = account.id
    auth_client = client.application.test_client(use_cookies=False)
    login = auth_client.post("/api/auth/login", json={"email": email, "password": password})
    assert login.status_code == 200
    return account_id, {"Authorization": f"Bearer {token}",
                        "X-CSRF-Token": issue_csrf_token(parse_cookie(login.headers["Set-Cookie"])["meadi_session"])}


def create_catalog_book(admin_client, book):
    response = admin_client.post("/api/books", json=book)
    assert response.status_code == 201, response.text
    return response.json


def configure_checkout(admin_client):
    delivery = admin_client.post("/api/admin/delivery-providers", json={
        "code": "local_checkout", "name": "Local Delivery", "provider_type": "local",
        "description": "Store-managed local delivery", "is_enabled": True,
        "shipping_fee_ugx": "5000.00", "shipping_fee_usd": "2.50",
        "public_metadata": {"estimated_days": "2-4 business days", "service_area": "Configured local area"},
    })
    assert delivery.status_code == 201, delivery.text
    unpriced = admin_client.post("/api/admin/delivery-providers", json={
        "code": "unpriced_pickup", "name": "Pickup not configured", "provider_type": "pickup",
        "is_enabled": True,
    })
    assert unpriced.status_code == 201, unpriced.text
    payment = admin_client.post("/api/admin/payments/methods", json={
        "code": "cod_checkout", "name": "Cash on Delivery", "provider": "manual",
        "method_type": "cash_on_delivery", "is_enabled": True,
    })
    assert payment.status_code == 201, payment.text
    gateway = admin_client.post("/api/admin/payments/methods", json={
        "code": "mtn_not_live", "name": "MTN Mobile Money", "provider": "mtn",
        "method_type": "mobile_money", "is_enabled": True,
        "public_metadata": {"instructions": "Must not be offered without a real gateway."},
    })
    assert gateway.status_code == 201, gateway.text
    return delivery.json, payment.json, unpriced.json


def create_manual_method(admin_client, code, name, method_type, *, enabled=True, instructions=None):
    metadata = {"instructions": instructions} if instructions else {}
    response = admin_client.post("/api/admin/payments/methods", json={
        "code": code, "name": name, "provider": "manual", "method_type": method_type,
        "is_enabled": enabled, "public_metadata": metadata,
    })
    assert response.status_code == 201, response.text
    return response.json


def address(account_id):
    return CustomerAddress(customer_id=account_id, recipient_name="Checkout Reader",
        phone="+256 700 123456", country="Uganda", region="Central", city="Kampala",
        street_address="Main Street", address_type="home", is_default_shipping=True,
        is_default_billing=True)


def test_customer_checkout_creates_order_delivery_payment_and_clears_cart(client, admin_client, engine, book, provision_user):
    record = create_catalog_book(admin_client, book)
    delivery, payment_method, _unpriced = configure_checkout(admin_client)
    account_id, headers = seed_customer(client, provision_user, engine, "checkout-reader@example.org")
    with Session(engine) as session:
        saved = address(account_id)
        session.add(saved)
        session.commit()
        saved_id = saved.id
    assert client.post("/api/customer/cart/items", json={"book_id": record["id"], "quantity": 2}, headers=headers).status_code == 200
    assert client.patch("/api/customer/cart/currency", json={"currency": "USD"}, headers=headers).status_code == 200
    options = client.get("/api/customer/checkout/options?currency=USD", headers=headers)
    assert options.status_code == 200
    assert [item["id"] for item in options.json["delivery_options"]] == [delivery["id"]]
    assert payment_method["id"] in [item["id"] for item in options.json["payment_methods"]]
    assert all(item["code"] != "mtn_not_live" for item in options.json["payment_methods"])
    payload = {"shipping_address_id": saved_id, "billing_address_id": saved_id,
        "delivery_provider_id": delivery["id"], "payment_method_id": payment_method["id"],
        "currency": "USD", "idempotency_key": "checkout-idempotency-001"}
    placed = client.post("/api/customer/orders", json=payload, headers=headers)
    assert placed.status_code == 200, placed.text
    order = placed.json
    assert order["total_amount"] == "12.50" and order["subtotal"] == "10.00"
    assert order["shipping_fee"] == "2.50" and order["discount_amount"] == "0.00"
    assert order["payment_status"] == "pending" and order["items"][0]["quantity"] == 2
    assert order["items"][0]["book_cover_image_url"] == book["cover_image_url"]
    assert order["delivery"]["provider_name"] == "Local Delivery"
    assert order["payments"][0]["method_name"] == "Cash on Delivery"
    assert "administrator_notes" not in placed.text and "created_by" not in placed.text
    assert client.get("/api/customer/cart", headers=headers).json["items"] == []
    repeated = client.post("/api/customer/orders", json=payload, headers=headers)
    assert repeated.status_code == 200 and repeated.json["order_number"] == order["order_number"]
    assert client.get(f"/api/customer/orders/{order['order_number']}", headers=headers).json["order_number"] == order["order_number"]
    tracking = client.get(f"/api/customer/orders/{order['order_number']}/tracking", headers=headers)
    assert tracking.status_code == 200 and tracking.json["provider_name"] == "Local Delivery"
    with Session(engine) as session:
        assert len(session.exec(select(Order)).all()) == 1
        assert len(session.exec(select(Delivery)).all()) == 1
        assert len(session.exec(select(Payment)).all()) == 1
        movements = session.exec(select(StockMovement)).all()
        assert len(movements) == 1 and movements[0].new_quantity == book["stock_quantity"]


def test_checkout_inline_address_rollback_and_order_ownership(client, admin_client, engine, book, provision_user):
    record = create_catalog_book(admin_client, book)
    delivery, payment_method, _unpriced = configure_checkout(admin_client)
    _account_id, headers = seed_customer(client, provision_user, engine, "inline-reader@example.org")
    assert client.post("/api/customer/cart/items", json={"book_id": record["id"], "quantity": 1}, headers=headers).status_code == 200
    inline = {"recipient_name": "Inline Reader", "phone": "+256 700 123456", "country": "Uganda",
        "region": "Central", "city": "Kampala", "street_address": "Second Street", "address_type": "home"}
    failed = {"shipping_address": inline, "billing_address": inline, "delivery_provider_id": delivery["id"],
        "payment_method_id": 99999, "currency": "UGX", "idempotency_key": "checkout-inline-failure-1",
        "save_new_addresses": True}
    response = client.post("/api/customer/orders", json=failed, headers=headers)
    assert response.status_code == 409
    assert client.get("/api/customer/cart", headers=headers).json["item_count"] == 1
    with Session(engine) as session:
        assert session.exec(select(Order)).all() == []
        assert session.exec(select(CustomerAddress).where(CustomerAddress.street_address == "Second Street")).all() == []
    success = failed | {"payment_method_id": payment_method["id"], "idempotency_key": "checkout-inline-success-2"}
    result = client.post("/api/customer/orders", json=success, headers=headers)
    assert result.status_code == 200 and result.json["shipping_address"]["street_address"] == "Second Street"
    other_id, other_headers = seed_customer(client, provision_user, engine, "other-order-reader@example.org")
    assert other_id != _account_id
    assert client.get(f"/api/customer/orders/{result.json['order_number']}", headers=other_headers).status_code == 404
    assert client.get(f"/api/customer/orders/{result.json['order_number']}/tracking", headers=other_headers).status_code == 404


def test_guest_checkout_is_rejected_and_unpriced_delivery_is_not_offered(client, admin_client, engine, provision_user):
    _delivery, _payment, unpriced = configure_checkout(admin_client)
    assert client.get("/api/customer/checkout/options?currency=USD").status_code == 403
    account_id, headers = seed_customer(client, provision_user, engine, "options-reader@example.org")
    options = client.get("/api/customer/checkout/options?currency=UGX", headers=headers).json
    assert all(item["id"] != unpriced["id"] for item in options["delivery_options"])


@pytest.mark.parametrize("method_type,name,instructions", [
    ("bank_transfer", "Bank Transfer", "Transfer to the configured store account."),
    ("cash_on_delivery", "Cash on Delivery", None),
])
def test_enabled_manual_payment_method_places_order_without_fabricating_payment(
        client, admin_client, engine, book, provision_user, method_type, name, instructions):
    record = create_catalog_book(admin_client, book)
    delivery, _cod, _unpriced = configure_checkout(admin_client)
    method = create_manual_method(admin_client, f"manual_{method_type}", name, method_type,
                                  instructions=instructions)
    account_id, headers = seed_customer(client, provision_user, engine, f"{method_type}@example.org")
    with Session(engine) as session:
        saved = address(account_id)
        session.add(saved)
        session.commit()
        address_id = saved.id
    assert client.post("/api/customer/cart/items", json={"book_id": record["id"], "quantity": 1},
                       headers=headers).status_code == 200
    options = client.get("/api/customer/checkout/options?currency=UGX", headers=headers)
    assert options.status_code == 200
    assert method["id"] in [entry["id"] for entry in options.json["payment_methods"]]
    payload = {"shipping_address_id": address_id, "billing_address_id": address_id,
        "delivery_provider_id": delivery["id"], "payment_method_id": method["id"],
        "currency": "UGX", "idempotency_key": f"manual-{method_type}-checkout-001"}
    placed = client.post("/api/customer/orders", json=payload, headers=headers)
    assert placed.status_code == 200, placed.text
    assert placed.json["payment_status"] == "pending"
    assert placed.json["payments"][0]["status"] == "pending"
    assert placed.json["payments"][0]["method_type"] == method_type
    assert client.get("/api/customer/cart", headers=headers).json["items"] == []
    with Session(engine) as session:
        order = session.exec(select(Order).where(Order.order_number == placed.json["order_number"])).one()
        payment = session.exec(select(Payment).where(Payment.order_id == order.id)).one()
        assert payment.status == "pending" and payment.paid_at is None
        assert order.inventory_deducted is False


def test_disabled_manual_method_is_rejected_and_cart_is_preserved(
        client, admin_client, engine, book, provision_user):
    record = create_catalog_book(admin_client, book)
    delivery, _cod, _unpriced = configure_checkout(admin_client)
    method = create_manual_method(admin_client, "disabled_bank", "Bank Transfer", "bank_transfer",
                                  enabled=False, instructions="Configured instructions")
    account_id, headers = seed_customer(client, provision_user, engine, "disabled-method@example.org")
    with Session(engine) as session:
        saved = address(account_id)
        session.add(saved)
        session.commit()
        address_id = saved.id
    assert client.post("/api/customer/cart/items", json={"book_id": record["id"], "quantity": 1},
                       headers=headers).status_code == 200
    payload = {"shipping_address_id": address_id, "billing_address_id": address_id,
        "delivery_provider_id": delivery["id"], "payment_method_id": method["id"],
        "currency": "UGX", "idempotency_key": "disabled-manual-checkout-001"}
    response = client.post("/api/customer/orders", json=payload, headers=headers)
    assert response.status_code == 409 and "payment method is unavailable" in response.text
    assert client.get("/api/customer/cart", headers=headers).json["item_count"] == 1
    with Session(engine) as session:
        assert session.exec(select(Order)).all() == []
        assert session.exec(select(Payment)).all() == []


def test_customer_can_cancel_only_their_pending_order_and_tracking_includes_timeline(
        client, admin_client, engine, book, provision_user):
    record = create_catalog_book(admin_client, book)
    delivery, method, _unpriced = configure_checkout(admin_client)
    account_id, headers = seed_customer(client, provision_user, engine, "cancel-reader@example.org")
    with Session(engine) as session:
        saved = address(account_id)
        session.add(saved)
        session.commit()
        address_id = saved.id
    assert client.post("/api/customer/cart/items", json={"book_id": record["id"], "quantity": 1},
                       headers=headers).status_code == 200
    payload = {"shipping_address_id": address_id, "billing_address_id": address_id,
        "delivery_provider_id": delivery["id"], "payment_method_id": method["id"],
        "currency": "UGX", "idempotency_key": "customer-cancel-order-001"}
    placed = client.post("/api/customer/orders", json=payload, headers=headers)
    assert placed.status_code == 200, placed.text
    order_number = placed.json["order_number"]
    tracking = client.get(f"/api/customer/orders/{order_number}/tracking", headers=headers)
    assert tracking.status_code == 200
    assert tracking.json["timeline"][-1]["status"] == "pending"
    assert tracking.json["shipped_at"] is None and tracking.json["delivered_at"] is None

    other_id, other_headers = seed_customer(client, provision_user, engine, "cancel-other@example.org")
    assert other_id != account_id
    assert client.post(f"/api/customer/orders/{order_number}/cancel", json={}, headers=other_headers).status_code == 404
    cancelled = client.post(f"/api/customer/orders/{order_number}/cancel", json={}, headers=headers)
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json["status"] == "cancelled"
    assert cancelled.json["delivery"]["status"] == "cancelled"
    assert cancelled.json["payments"][0]["status"] == "cancelled"
    assert cancelled.json["delivery"]["timeline"][-1]["status"] == "cancelled"
    assert client.post(f"/api/customer/orders/{order_number}/cancel", json={}, headers=headers).status_code == 409
    with Session(engine) as session:
        order = session.exec(select(Order).where(Order.order_number == order_number)).one()
        payment = session.exec(select(Payment).where(Payment.order_id == order.id)).one()
        assert order.inventory_deducted is False and payment.paid_at is None and payment.status == "cancelled"
