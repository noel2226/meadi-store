"""Order API, validation, historical snapshots, and stock movement regression tests."""

from datetime import date

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import inspect
from sqlmodel import Session, select
from sqlmodel import SQLModel

from app.models.customer import CustomerAddress
from app.models.order import Order, OrderItem
from app.models.inventory import StockMovement
from app.models.book import Book
from app.models.customer import Customer
from app.models.identity import Account
from app.core.auth import CSRF_COOKIE_NAME, SESSION_COOKIE_NAME, issue_csrf_token


def test_order_migration_matches_registered_models(client, engine):
    assert {"order_record", "order_item"}.issubset(inspect(engine).get_table_names())
    with engine.connect() as connection:
        assert compare_metadata(MigrationContext.configure(connection), SQLModel.metadata) == []


def book(admin_client, slug="order-book", stock=4):
    response = admin_client.post("/api/books", json={
        "slug": slug, "title_en": "A New Book", "title_ti": "ሓዲሽ መጽሓፍ",
        "author_en": "Selam", "author_ti": "ሰላም", "description_en": "A story.",
        "description_ti": "ታሪኽ።", "book_format": "physical", "category": "fiction",
        "price_ugx": "20000.00", "price_usd": "6.50", "stock_quantity": stock,
    })
    assert response.status_code == 201, response.text
    return response.json


def payload(customer_record, book_id, **changes):
    customer_id, address_id = customer_record
    return {"customer_id": customer_id, "shipping_address_id": address_id,
            "billing_address_id": address_id, "currency": "UGX",
            "items": [{"book_id": book_id, "quantity": 2}],
            "shipping_fee": "3000.00", "discount_amount": "1000.00"} | changes


def create(admin_client, customer_record, book_id, **changes):
    response = admin_client.post("/api/admin/orders", json=payload(customer_record, book_id, **changes))
    assert response.status_code == 201, response.text
    return response.json


def stock(admin_client, book_id):
    response = admin_client.get(f"/api/admin/inventory/{book_id}")
    assert response.status_code == 200
    return response.json["stock_quantity"]


def movements(admin_client, book_id):
    response = admin_client.get("/api/admin/inventory/movements", query_string={"book_id": book_id})
    assert response.status_code == 200
    return response.json["items"]


def test_create_pending_listing_filters_and_snapshots(admin_client, customer_record, engine):
    source = book(admin_client)
    order = create(admin_client, customer_record, source["id"])
    assert order["order_number"].startswith("MEA-")
    assert order["status"] == "pending" and order["payment_status"] == "unpaid"
    assert order["inventory_deducted"] is False
    assert order["subtotal"] == "40000.00" and order["total_amount"] == "42000.00"
    assert order["item_count"] == 2 and order["items"][0]["book_title_ti"] == "ሓዲሽ መጽሓፍ"
    assert stock(admin_client, source["id"]) == 4
    assert len(movements(admin_client, source["id"])) == 1
    with Session(engine) as session:
        assert session.exec(select(Order)).one().id == order["id"]
        assert session.exec(select(OrderItem)).one().book_id == source["id"]
        address = session.get(CustomerAddress, customer_record[1])
        address.street_address = "Changed after sale"
        session.add(address)
        session.commit()
    changed = admin_client.patch(f"/api/books/{source['id']}", json={"title_en": "Renamed Book", "price_ugx": "99000.00"})
    assert changed.status_code == 200, changed.text
    detail = admin_client.get(f"/api/admin/orders/{order['id']}")
    assert detail.status_code == 200
    assert detail.json["shipping_address"]["street_address"] == "Book Street 4"
    assert detail.json["items"][0]["book_title"] == "A New Book"
    assert detail.json["items"][0]["unit_price"] == "20000.00"
    for filters in ({"search": order["order_number"]}, {"search": "Selam"},
                    {"customer_id": customer_record[0]}, {"status": "pending"},
                    {"payment_status": "unpaid"}, {"date_from": date.today().isoformat()},
                    {"date_to": date.today().isoformat()}):
        result = admin_client.get("/api/admin/orders", query_string=filters)
        assert result.status_code == 200, result.text
        assert [item["id"] for item in result.json["items"]] == [order["id"]]
        assert "shipping_address" not in result.json["items"][0]
        assert "customer_email" not in result.json["items"][0]
        assert result.json["overview"]["total"] == 1
    assert admin_client.get("/api/admin/orders", query_string={"status": "delivered"}).json["items"] == []


def test_confirmation_and_cancellation_adjust_inventory_once(admin_client, customer_record):
    source = book(admin_client)
    order = create(admin_client, customer_record, source["id"])
    url = f"/api/admin/orders/{order['id']}/status"
    confirmed = admin_client.patch(url, json={"status": "confirmed"})
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json["inventory_deducted"] is True and stock(admin_client, source["id"]) == 2
    assert admin_client.patch(url, json={"status": "confirmed"}).status_code == 409
    assert stock(admin_client, source["id"]) == 2
    cancelled = admin_client.patch(url, json={"status": "cancelled"})
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json["inventory_deducted"] is False and stock(admin_client, source["id"]) == 4
    assert admin_client.patch(url, json={"status": "cancelled"}).status_code == 409
    assert stock(admin_client, source["id"]) == 4
    history = movements(admin_client, source["id"])
    assert len(history) == 3
    assert [move["reason"] for move in history[:2]] == ["order_cancelled", "order_confirmed"]


def test_pending_cancel_does_not_restore_stock(admin_client, customer_record):
    source = book(admin_client)
    order = create(admin_client, customer_record, source["id"])
    result = admin_client.patch(f"/api/admin/orders/{order['id']}/status", json={"status": "cancelled"})
    assert result.status_code == 200
    assert stock(admin_client, source["id"]) == 4
    assert len(movements(admin_client, source["id"])) == 1


def test_multiple_books_confirm_atomically(admin_client, customer_record):
    first = book(admin_client, "first", stock=3)
    second = book(admin_client, "second", stock=2)
    order = create(admin_client, customer_record, first["id"], items=[
        {"book_id": first["id"], "quantity": 2}, {"book_id": second["id"], "quantity": 2},
    ])
    changed = admin_client.post(f"/api/admin/inventory/{second['id']}/adjust", json={
        "action": "set", "quantity": 1, "reason": "Manual count"})
    assert changed.status_code == 200
    response = admin_client.patch(f"/api/admin/orders/{order['id']}/status", json={"status": "confirmed"})
    assert response.status_code == 409
    assert stock(admin_client, first["id"]) == 3
    assert stock(admin_client, second["id"]) == 1
    assert len(movements(admin_client, first["id"])) == 1
    assert admin_client.get(f"/api/admin/orders/{order['id']}").json["status"] == "pending"


def test_ineligible_customer_and_foreign_address_rejected(admin_client, customer_record, engine):
    source = book(admin_client)
    with Session(engine) as session:
        customer = session.get(Customer, customer_record[0])
        customer.status = "suspended"
        session.add(customer)
        session.commit()
    blocked = admin_client.post("/api/admin/orders", json=payload(customer_record, source["id"]))
    assert blocked.status_code == 409
    with Session(engine) as session:
        customer = session.get(Customer, customer_record[0])
        customer.status = "active"
        session.add(customer)
        account = session.get(Account, customer_record[0])
        account.email_verified = False
        session.add(account)
        session.commit()
    assert admin_client.post("/api/admin/orders", json=payload(customer_record, source["id"])).status_code == 409
    with Session(engine) as session:
        account = session.get(Account, customer_record[0])
        account.email_verified = True
        session.add(account)
        session.commit()
    bad_address = admin_client.post("/api/admin/orders", json=payload(customer_record, source["id"], billing_address_id=99999))
    assert bad_address.status_code == 422
    assert admin_client.get("/api/admin/orders").json["total"] == 0
    assert stock(admin_client, source["id"]) == 4


def test_confirmation_rechecks_stock_and_rolls_back(admin_client, customer_record):
    source = book(admin_client)
    order = create(admin_client, customer_record, source["id"])
    adjustment = admin_client.post(f"/api/admin/inventory/{source['id']}/adjust", json={
        "action": "set", "quantity": 1, "reason": "Counted shelves"})
    assert adjustment.status_code == 200, adjustment.text
    before = len(movements(admin_client, source["id"]))
    failed = admin_client.patch(f"/api/admin/orders/{order['id']}/status", json={"status": "confirmed"})
    assert failed.status_code == 409 and "stock" in failed.json["detail"].lower()
    assert stock(admin_client, source["id"]) == 1
    assert len(movements(admin_client, source["id"])) == before
    assert admin_client.get(f"/api/admin/orders/{order['id']}").json["status"] == "pending"


@pytest.mark.parametrize("changes", [
    {"items": []}, {"items": [{"book_id": 9999, "quantity": 1}]},
    {"items": [{"book_id": 1, "quantity": 0}]},
    {"items": [{"book_id": 1, "quantity": 5}]},
    {"items": [{"book_id": 1, "quantity": 1}, {"book_id": 1, "quantity": 1}]},
    {"shipping_address_id": 9999}, {"discount_amount": "999999.00"},
    {"currency": "EUR"}, {"total_amount": "0.01"},
])
def test_invalid_creation_rejected_without_stock_change(admin_client, customer_record, changes):
    source = book(admin_client)
    data = payload(customer_record, source["id"])
    if "items" in changes and changes["items"]:
        changes = {**changes, "items": [{**item, "book_id": source["id"] if item["book_id"] == 1 else item["book_id"]} for item in changes["items"]]}
    response = admin_client.post("/api/admin/orders", json=data | changes)
    assert response.status_code in {400, 404, 409, 422}, response.text
    assert stock(admin_client, source["id"]) == 4
    assert len(movements(admin_client, source["id"])) == 1


def test_status_notes_fees_payment_and_transition_validation(admin_client, customer_record):
    source = book(admin_client)
    order = create(admin_client, customer_record, source["id"])
    url = f"/api/admin/orders/{order['id']}"
    changed = admin_client.patch(url, json={"shipping_fee": "5000.00", "administrator_notes": "Call customer"})
    assert changed.status_code == 200, changed.text
    assert changed.json["total_amount"] == "44000.00"
    assert changed.json["customer_notes"] is None
    assert admin_client.patch(url, json={"discount_amount": "99000.00"}).status_code == 422
    assert admin_client.patch(url + "/status", json={"status": "shipped"}).status_code == 409
    assert admin_client.patch(url, json={"payment_status": "refunded"}).status_code == 422
    assert admin_client.patch(url, json={"payment_status": "paid"}).status_code == 422
    assert admin_client.patch(url + "/status", json={"status": "confirmed"}).status_code == 200
    assert admin_client.patch(url, json={"shipping_fee": "1.00"}).status_code == 409
    for status in ("processing", "ready_for_shipment", "shipped", "delivered"):
        step = admin_client.patch(url + "/status", json={"status": status})
        assert step.status_code == 200, step.text
    assert admin_client.patch(url + "/status", json={"status": "cancelled"}).status_code == 409
    assert admin_client.patch(url, json={"payment_status": "partially_refunded"}).status_code == 422
    assert admin_client.patch(url, json={"payment_status": "refunded"}).status_code == 422
    assert stock(admin_client, source["id"]) == 2


def test_only_admin_can_access_orders(client, signed_in, customer_record, admin_client):
    source = book(admin_client)
    data = payload(customer_record, source["id"])
    customer_client, _ = signed_in("customer")
    for test_client in (client, customer_client):
        assert test_client.get("/api/admin/orders").status_code in {401, 403}
        assert test_client.post("/api/admin/orders", json=data).status_code in {401, 403}
    order = create(admin_client, customer_record, source["id"])
    for test_client in (client, customer_client):
        assert test_client.get(f"/api/admin/orders/{order['id']}").status_code in {401, 403}
        assert test_client.patch(f"/api/admin/orders/{order['id']}", json={"administrator_notes": "x"}).status_code in {401, 403}
        assert test_client.patch(f"/api/admin/orders/{order['id']}/status", json={"status": "confirmed"}).status_code in {401, 403}
    assert stock(admin_client, source["id"]) == 4


def test_admin_cookie_session_requires_csrf(client, customer_record, admin_client):
    source = book(admin_client)
    token = admin_client.environ_base["HTTP_AUTHORIZATION"].removeprefix("Bearer ")
    cookie_client = client.application.test_client()
    cookie_client.set_cookie(SESSION_COOKIE_NAME, token)
    csrf = issue_csrf_token(token)
    cookie_client.set_cookie(CSRF_COOKIE_NAME, csrf)
    data = payload(customer_record, source["id"])
    assert cookie_client.post("/api/admin/orders", json=data).status_code == 403
    authorized = cookie_client.post("/api/admin/orders", json=data, headers={"X-CSRF-Token": csrf})
    assert authorized.status_code == 201, authorized.text
