"""Delivery API and order fulfillment tests on disposable migrated databases."""

from datetime import UTC, date, datetime

import pytest
from alembic import command
from alembic.config import Config
from alembic.util import CommandError
from pathlib import Path
from sqlalchemy import inspect
from sqlmodel import Session, select

from app.core.auth import CSRF_COOKIE_NAME, SESSION_COOKIE_NAME, issue_csrf_token
from app.models.delivery import Delivery, DeliveryProvider, DeliveryStatusHistory
from app.services import orders


def make_order(admin_client, customer_record, *, book_format="physical", suffix="delivery"):
    created = admin_client.post("/api/books", json={
        "slug": f"{suffix}-book", "title_en": "Delivery Book", "title_ti": "መጽሓፍ መርከብ",
        "author_en": "Selam", "author_ti": "ሰላም", "description_en": "A story.",
        "description_ti": "ታሪኽ።", "book_format": book_format, "category": "fiction",
        "price_ugx": "20000.00", "price_usd": "6.50", "stock_quantity": 5,
    })
    assert created.status_code == 201, created.text
    customer_id, address_id = customer_record
    response = admin_client.post("/api/admin/orders", json={
        "customer_id": customer_id, "shipping_address_id": address_id,
        "billing_address_id": address_id, "currency": "UGX",
        "shipping_fee": "2000.00", "items": [{"book_id": created.json["id"], "quantity": 1}],
    })
    assert response.status_code == 201, response.text
    return response.json, created.json


def ready(admin_client, order):
    path = f"/api/admin/orders/{order['id']}/status"
    for status in ("confirmed", "processing", "ready_for_shipment"):
        result = admin_client.patch(path, json={"status": status})
        assert result.status_code == 200, result.text
    return admin_client.get(f"/api/admin/orders/{order['id']}").json


def provider(admin_client, code="local_delivery"):
    response = admin_client.get("/api/admin/delivery-providers")
    assert response.status_code == 200
    return next(row for row in response.json if row["code"] == code)


def create(admin_client, order, provider_id, **changes):
    response = admin_client.post("/api/admin/deliveries", json={
        "order_id": order["id"], "provider_id": provider_id,
        "currency": order["currency"], "shipping_fee": order["shipping_fee"],
        **changes,
    })
    assert response.status_code == 201, response.text
    return response.json


def change(admin_client, delivery, status, reason=None):
    return admin_client.patch(f"/api/admin/deliveries/{delivery['id']}/status", json={
        "status": status, "reason": reason,
    })


def test_provider_seed_crud_and_validation(admin_client):
    methods = admin_client.get("/api/admin/delivery-providers").json
    assert {row["code"] for row in methods} == {"local_delivery", "meadi_delivery", "customer_pickup", "dhl", "fedex"}
    local = provider(admin_client)
    edited = admin_client.patch(f"/api/admin/delivery-providers/{local['id']}", json={
        "name": "Local Courier", "contact_phone": "+256700123456",
        "contact_email": "dispatch@example.org", "website": "https://example.org/track",
        "public_metadata": {"service_area": "Kampala"}, "display_order": 7,
    })
    assert edited.status_code == 200, edited.text
    assert edited.json["name"] == "Local Courier" and edited.json["public_metadata"]["service_area"] == "Kampala"
    assert admin_client.patch(f"/api/admin/delivery-providers/{local['id']}", json={
        "public_metadata": {"api_key": "hidden"}}).status_code == 422
    assert admin_client.patch(f"/api/admin/delivery-providers/{local['id']}", json={"password": "hidden"}).status_code == 422
    duplicated = admin_client.post("/api/admin/delivery-providers", json={
        "code": "local_delivery", "name": "Duplicate Local", "provider_type": "local"})
    assert duplicated.status_code == 409
    created = admin_client.post("/api/admin/delivery-providers", json={
        "code": "city_courier", "name": "City Courier", "provider_type": "local"})
    assert created.status_code == 201, created.text
    deleted = admin_client.delete(f"/api/admin/delivery-providers/{created.json['id']}")
    assert deleted.status_code == 200 and deleted.json["deleted"] is True
    assert not any(row["code"] == "city_courier" for row in admin_client.get("/api/admin/delivery-providers").json)


def test_creation_eligibility_and_duplicate_prevention(admin_client, customer_record):
    order, book = make_order(admin_client, customer_record)
    local = provider(admin_client)
    path = "/api/admin/deliveries"
    data = {"order_id": order["id"], "provider_id": local["id"]}
    assert admin_client.post(path, json=data).status_code == 409
    assert admin_client.patch(f"/api/admin/orders/{order['id']}/status", json={"status": "confirmed"}).status_code == 200
    assert admin_client.post(path, json=data).status_code == 409
    assert admin_client.patch(f"/api/admin/orders/{order['id']}/status", json={"status": "processing"}).status_code == 200
    assert admin_client.post(path, json=data).status_code == 409
    assert admin_client.patch(f"/api/admin/orders/{order['id']}/status", json={"status": "ready_for_shipment"}).status_code == 200
    wrong_fee = admin_client.post(path, json=data | {"shipping_fee": "5.00"})
    assert wrong_fee.status_code == 422
    assert admin_client.post(path, json=data | {"currency": "USD"}).status_code == 422
    assert admin_client.post(path, json=data | {"provider_id": 99999}).status_code == 404
    admin_client.patch(f"/api/admin/delivery-providers/{local['id']}", json={"is_enabled": False})
    assert admin_client.post(path, json=data).status_code == 409
    admin_client.patch(f"/api/admin/delivery-providers/{local['id']}", json={"is_enabled": True})
    delivery = create(admin_client, order, local["id"])
    assert delivery["status"] == "pending" and delivery["order_status"] == "ready_for_shipment"
    assert delivery["shipping_fee"] == "2000.00" and delivery["currency"] == "UGX"
    assert delivery["recipient_name"] == order["shipping_address"]["recipient_name"]
    assert delivery["address_snapshot"] == order["shipping_address"]
    assert delivery["history"][0]["new_status"] == "pending"
    assert admin_client.post(path, json=data).status_code == 409
    assert admin_client.get(f"/api/admin/inventory/{book['id']}").json["stock_quantity"] == 4
    assert admin_client.get(f"/api/admin/orders/{order['id']}").json["payment_status"] == "unpaid"


def test_ebook_only_order_cannot_have_delivery(admin_client, customer_record):
    order, _ = make_order(admin_client, customer_record, book_format="ebook")
    ready(admin_client, order)
    response = admin_client.post("/api/admin/deliveries", json={
        "order_id": order["id"], "provider_id": provider(admin_client)["id"]})
    assert response.status_code == 409


def test_status_flow_history_timestamps_and_order_sync(admin_client, customer_record):
    order, book = make_order(admin_client, customer_record)
    ready(admin_client, order)
    delivery = create(admin_client, order, provider(admin_client)["id"], tracking_number="LOCAL-100",
                      estimated_delivery_date=date.today().isoformat())
    order_path = f"/api/admin/orders/{order['id']}"
    assert admin_client.patch(order_path + "/status", json={"status": "shipped"}).status_code == 409
    for status in ("preparing", "ready_for_pickup", "shipped", "in_transit", "out_for_delivery", "delivered"):
        response = change(admin_client, delivery, status)
        assert response.status_code == 200, response.text
        assert response.json["status"] == status
        current_order = admin_client.get(order_path).json
        assert current_order["payment_status"] == "unpaid"
        if status == "shipped":
            assert current_order["status"] == "shipped" and current_order["fulfillment_status"] == "shipped"
            shipped_at = response.json["shipped_at"]
            assert shipped_at
        if status == "delivered":
            assert current_order["status"] == "delivered" and current_order["fulfillment_status"] == "delivered"
            assert response.json["delivered_at"] and response.json["shipped_at"] == shipped_at
    assert change(admin_client, delivery, "delivered").status_code == 409
    assert change(admin_client, delivery, "returned", "Customer returned").status_code == 409
    detail = admin_client.get(f"/api/admin/deliveries/{delivery['id']}").json
    assert len(detail["history"]) == 7
    assert [entry["new_status"] for entry in detail["history"]] == [
        "pending", "preparing", "ready_for_pickup", "shipped", "in_transit", "out_for_delivery", "delivered"]
    assert admin_client.get(f"/api/admin/inventory/{book['id']}").json["stock_quantity"] == 4


def test_list_search_filter_sort_pagination_and_detail(admin_client, customer_record):
    order, _ = make_order(admin_client, customer_record)
    ready(admin_client, order)
    local = provider(admin_client)
    delivery = create(admin_client, order, local["id"], tracking_number="SEARCH-123")
    detail = admin_client.get(f"/api/admin/deliveries/{delivery['id']}")
    assert detail.status_code == 200 and detail.json["customer_email"] == order["customer_email"]
    assert detail.json["provider_name"] == local["name"]
    for filters in ({"search": delivery["reference"]}, {"search": order["order_number"]},
                    {"search": "SEARCH-123"}, {"search": order["customer_name"]},
                    {"status": "pending"}, {"provider_id": local["id"]},
                    {"date_from": date.today().isoformat()}, {"date_to": date.today().isoformat()},
                    {"sort_by": "estimated_delivery_date", "sort_direction": "asc"},
                    {"page": 1, "per_page": 1}):
        listed = admin_client.get("/api/admin/deliveries", query_string=filters)
        assert listed.status_code == 200, listed.text
        assert [item["id"] for item in listed.json["items"]] == [delivery["id"]]
        assert "administrator_notes" not in listed.json["items"][0]
    assert admin_client.get("/api/admin/deliveries", query_string={"status": "delivered"}).json["total"] == 0
    assert admin_client.get("/api/admin/deliveries", query_string={"sort_by": "invalid"}).status_code == 422
    assert admin_client.get("/api/admin/deliveries/99999").status_code == 404


def test_edit_tracking_provider_notes_and_address_correction(admin_client, customer_record):
    order, _ = make_order(admin_client, customer_record)
    ready(admin_client, order)
    delivery = create(admin_client, order, provider(admin_client)["id"])
    other = provider(admin_client, "meadi_delivery")
    url = f"/api/admin/deliveries/{delivery['id']}"
    changed = admin_client.patch(url, json={"provider_id": other["id"], "tracking_number": "M-100",
                                          "estimated_delivery_date": "2027-01-02",
                                          "administrator_notes": "Call recipient", "delivery_notes": "Leave at door"})
    assert changed.status_code == 200, changed.text
    assert changed.json["provider_id"] == other["id"] and changed.json["tracking_number"] == "M-100"
    assert changed.json["estimated_delivery_date"] == "2027-01-02"
    assert changed.json["address_snapshot"] == order["shipping_address"]
    assert admin_client.patch(url, json={"recipient_phone": "+256711123456"}).status_code == 422
    correction = dict(order["shipping_address"], street_address="Corrected Street 7")
    fixed = admin_client.patch(url, json={"address_snapshot": correction,
                                          "address_correction_reason": "Customer confirmed new street"})
    assert fixed.status_code == 200, fixed.text
    assert fixed.json["address_snapshot"]["street_address"] == "Corrected Street 7"
    assert admin_client.get(f"/api/admin/orders/{order['id']}").json["shipping_address"] == order["shipping_address"]
    assert fixed.json["history"][-1]["reason"].startswith("Address/contact corrected")


def test_failed_retry_returned_and_cancelled_paths(admin_client, customer_record):
    order, _ = make_order(admin_client, customer_record)
    ready(admin_client, order)
    delivery = create(admin_client, order, provider(admin_client)["id"])
    assert change(admin_client, delivery, "preparing").status_code == 200
    assert change(admin_client, delivery, "failed").status_code == 422
    assert change(admin_client, delivery, "failed", "Courier unavailable").status_code == 200
    assert change(admin_client, delivery, "ready_for_pickup").status_code == 409
    assert change(admin_client, delivery, "preparing").status_code == 422
    assert change(admin_client, delivery, "preparing", "Retry with another courier").status_code == 200
    assert change(admin_client, delivery, "ready_for_pickup").status_code == 200
    assert change(admin_client, delivery, "shipped").status_code == 200
    assert change(admin_client, delivery, "failed", "Recipient not reachable").status_code == 200
    assert change(admin_client, delivery, "preparing", "Retry").status_code == 409
    assert change(admin_client, delivery, "in_transit", "Retry shipment").status_code == 200
    returned = change(admin_client, delivery, "returned", "Returned to sender")
    assert returned.status_code == 200 and returned.json["delivered_at"] is None
    assert admin_client.get(f"/api/admin/orders/{order['id']}").json["status"] == "shipped"
    assert change(admin_client, delivery, "delivered").status_code == 409

    other_order, _ = make_order(admin_client, customer_record, suffix="cancel")
    ready(admin_client, other_order)
    second = create(admin_client, other_order, provider(admin_client)["id"])
    assert admin_client.patch(f"/api/admin/orders/{other_order['id']}/status", json={"status": "cancelled"}).status_code == 409
    assert change(admin_client, second, "cancelled").status_code == 422
    assert change(admin_client, second, "cancelled", "Customer requested cancellation").status_code == 200
    assert admin_client.patch(f"/api/admin/orders/{other_order['id']}/status", json={"status": "cancelled"}).status_code == 200
    assert change(admin_client, second, "preparing").status_code == 409


def test_referenced_provider_delete_disables_and_tracking_conflict_rolls_back(admin_client, customer_record, engine):
    order, _ = make_order(admin_client, customer_record)
    ready(admin_client, order)
    local = provider(admin_client)
    delivery = create(admin_client, order, local["id"], tracking_number="TRACK-ONE")
    disabled = admin_client.delete(f"/api/admin/delivery-providers/{local['id']}")
    assert disabled.status_code == 200 and disabled.json["deleted"] is False
    assert disabled.json["provider"]["is_enabled"] is False
    assert admin_client.get(f"/api/admin/deliveries/{delivery['id']}").status_code == 200
    second_order, _ = make_order(admin_client, customer_record, suffix="conflict")
    ready(admin_client, second_order)
    other = provider(admin_client, "meadi_delivery")
    second = create(admin_client, second_order, other["id"], tracking_number="TRACK-TWO")
    admin_client.patch(f"/api/admin/delivery-providers/{local['id']}", json={"is_enabled": True})
    failed = admin_client.patch(f"/api/admin/deliveries/{second['id']}", json={
        "provider_id": local["id"], "tracking_number": "TRACK-ONE", "administrator_notes": "Must roll back"})
    assert failed.status_code == 409
    refreshed = admin_client.get(f"/api/admin/deliveries/{second['id']}").json
    assert refreshed["provider_id"] == other["id"] and refreshed["tracking_number"] == "TRACK-TWO"
    assert refreshed["administrator_notes"] is None
    with Session(engine) as session:
        assert session.exec(select(DeliveryStatusHistory).where(DeliveryStatusHistory.delivery_id == second["id"])).all()


def test_admin_only_and_cookie_csrf(client, signed_in, admin_client, customer_record):
    order, _ = make_order(admin_client, customer_record)
    ready(admin_client, order)
    data = {"order_id": order["id"], "provider_id": provider(admin_client)["id"]}
    ordinary, _ = signed_in("customer")
    for test_client in (client, ordinary):
        assert test_client.get("/api/admin/deliveries").status_code in {401, 403}
        assert test_client.get("/api/admin/delivery-providers").status_code in {401, 403}
        assert test_client.post("/api/admin/deliveries", json=data).status_code in {401, 403}
    token = admin_client.environ_base["HTTP_AUTHORIZATION"].removeprefix("Bearer ")
    browser = client.application.test_client()
    browser.set_cookie(SESSION_COOKIE_NAME, token)
    csrf = issue_csrf_token(token)
    browser.set_cookie(CSRF_COOKIE_NAME, csrf)
    assert browser.post("/api/admin/deliveries", json=data).status_code == 403
    assert browser.post("/api/admin/deliveries", json=data, headers={"X-CSRF-Token": csrf}).status_code == 201


def test_delivery_migration_seed_and_safe_rollback(client, engine, admin_client):
    assert {"delivery", "delivery_provider", "delivery_status_history"}.issubset(inspect(engine).get_table_names())
    config = Config(str(Path(__file__).resolve().parents[1] / "backend" / "alembic.ini"))
    with engine.connect() as connection:
        config.attributes["connection"] = connection
        command.downgrade(config, "0010_payment_management")
    assert "delivery_provider" not in inspect(engine).get_table_names()
    with engine.connect() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "head")
    assert len(admin_client.get("/api/admin/delivery-providers").json) == 5


def test_delivery_migration_refuses_to_erase_modified_provider(admin_client, engine):
    local = provider(admin_client)
    assert admin_client.patch(f"/api/admin/delivery-providers/{local['id']}", json={"name": "Custom Local"}).status_code == 200
    config = Config(str(Path(__file__).resolve().parents[1] / "backend" / "alembic.ini"))
    with engine.connect() as connection:
        config.attributes["connection"] = connection
        with pytest.raises(CommandError, match="configuration has been changed"):
            command.downgrade(config, "0010_payment_management")


def test_delivery_status_rollback_on_order_transition_failure(admin_client, customer_record, monkeypatch):
    order, _ = make_order(admin_client, customer_record)
    ready(admin_client, order)
    delivery = create(admin_client, order, provider(admin_client)["id"])
    change(admin_client, delivery, "preparing")
    change(admin_client, delivery, "ready_for_pickup")
    def fail_after_stage(session, locked_order, status, admin_id, **kwargs):
        locked_order.status = "shipped"
        session.add(locked_order)
        raise RuntimeError("Injected failure")
    monkeypatch.setattr(orders, "stage_status_change", fail_after_stage)
    response = change(admin_client, delivery, "shipped")
    assert response.status_code == 500
    assert admin_client.get(f"/api/admin/deliveries/{delivery['id']}").json["status"] == "ready_for_pickup"
    assert admin_client.get(f"/api/admin/orders/{order['id']}").json["status"] == "ready_for_shipment"
