"""Manual payment and refund API tests against a disposable migrated database."""

from decimal import Decimal
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from alembic.util import CommandError
from sqlalchemy import inspect
from sqlmodel import Session, select

from app.models.payment import Payment, PaymentMethod, PaymentRefund, PaymentStatusHistory
from app.core.auth import CSRF_COOKIE_NAME, SESSION_COOKIE_NAME, issue_csrf_token
from app.services.payment_gateways import (AirtelAdapter, FlutterwaveAdapter, GatewayNotConfigured,
                                            GatewayPaymentRequest, GatewayRefundRequest, GatewayResult,
                                            MTNAdapter, PesapalAdapter, get_gateway)


def make_order(admin_client, customer_record, amount="20000.00"):
    book = admin_client.post("/api/books", json={
        "slug": "payment-book", "title_en": "Payment Book", "title_ti": "መጽሓፍ ክፍሊት",
        "author_en": "Selam", "author_ti": "ሰላም", "description_en": "A story.",
        "description_ti": "ታሪኽ።", "book_format": "physical", "category": "fiction",
        "price_ugx": amount, "price_usd": "6.50", "stock_quantity": 5,
    })
    assert book.status_code == 201, book.text
    customer_id, address_id = customer_record
    order = admin_client.post("/api/admin/orders", json={
        "customer_id": customer_id, "shipping_address_id": address_id,
        "billing_address_id": address_id, "currency": "UGX",
        "items": [{"book_id": book.json["id"], "quantity": 1}],
    })
    assert order.status_code == 201, order.text
    return order.json, book.json


def method(admin_client, code="bank_transfer"):
    response = admin_client.get("/api/admin/payments/methods")
    assert response.status_code == 200, response.text
    return next(item for item in response.json if item["code"] == code)


def record(admin_client, order, method_id, amount="20000.00", **changes):
    response = admin_client.post("/api/admin/payments", json={
        "order_id": order["id"], "method_id": method_id, "amount": amount,
        "currency": order["currency"], **changes,
    })
    assert response.status_code == 201, response.text
    return response.json


def verify(admin_client, payment, reference="BANK-001", **changes):
    return admin_client.post(f"/api/admin/payments/{payment['id']}/verify", json={
        "provider_transaction_reference": reference,
        "verification_notes": "Verified against bank statement",
        **changes,
    })


def test_methods_seeded_editable_and_secrets_rejected(admin_client):
    methods = admin_client.get("/api/admin/payments/methods").json
    assert {item["code"] for item in methods} == {"mtn_mobile_money", "airtel_money", "visa",
        "mastercard", "bank_transfer", "cash_on_delivery"}
    bank = method(admin_client)
    updated = admin_client.patch(f"/api/admin/payments/methods/{bank['id']}", json={
        "name": "Direct Bank Transfer", "description": "Use your bank app.",
        "display_order": 7, "public_metadata": {"instructions": "Show proof of transfer"},
    })
    assert updated.status_code == 200, updated.text
    assert updated.json["name"] == "Direct Bank Transfer"
    assert updated.json["public_metadata"]["instructions"] == "Show proof of transfer"
    disabled = admin_client.patch(f"/api/admin/payments/methods/{bank['id']}/enabled", json={"is_enabled": False})
    assert disabled.status_code == 200 and disabled.json["is_enabled"] is False
    duplicate = admin_client.post("/api/admin/payments/methods", json={
        "code": "bank_transfer", "name": "Other bank", "provider": "manual", "method_type": "bank_transfer"})
    assert duplicate.status_code == 409
    secret = admin_client.patch(f"/api/admin/payments/methods/{bank['id']}", json={
        "public_metadata": {"api_key": "must-not-be-saved"}})
    assert secret.status_code == 422
    assert admin_client.patch(f"/api/admin/payments/methods/{bank['id']}", json={"password": "x"}).status_code == 422
    created = admin_client.post("/api/admin/payments/methods", json={
        "code": "direct_cash", "name": "Direct Cash", "provider": "manual",
        "method_type": "cash_on_delivery", "is_enabled": False})
    assert created.status_code == 201, created.text


def test_pristine_payment_migration_can_roll_back_without_order_loss(client, engine):
    config = Config(str(Path(__file__).resolve().parents[1] / "backend" / "alembic.ini"))
    with engine.connect() as connection:
        config.attributes["connection"] = connection
        command.downgrade(config, "0009_order_management")
    assert "payment_method" not in inspect(engine).get_table_names()
    assert "order_record" in inspect(engine).get_table_names()
    with engine.connect() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "head")
    with Session(engine) as session:
        assert len(session.exec(select(PaymentMethod)).all()) == 6


def test_edited_method_blocks_destructive_rollback(admin_client, engine):
    bank = method(admin_client)
    assert admin_client.patch(f"/api/admin/payments/methods/{bank['id']}", json={"name": "Custom Bank"}).status_code == 200
    config = Config(str(Path(__file__).resolve().parents[1] / "backend" / "alembic.ini"))
    with engine.connect() as connection:
        config.attributes["connection"] = connection
        with pytest.raises(CommandError, match="configuration has been changed"):
            command.downgrade(config, "0009_order_management")
    assert "payment_method" in inspect(engine).get_table_names()


def test_manual_payment_verification_history_and_listing(admin_client, customer_record, engine):
    order, book = make_order(admin_client, customer_record)
    bank = method(admin_client)
    payment = record(admin_client, order, bank["id"], provider_transaction_reference="BANK-001")
    assert payment["status"] == "pending" and payment["paid_at"] is None
    assert payment["source"] == "manual" and payment["order_balance"] == "20000.00"
    assert payment["history"][0]["previous_status"] is None
    assert admin_client.get(f"/api/admin/orders/{order['id']}").json["payment_status"] == "pending"
    assert admin_client.get(f"/api/admin/inventory/{book['id']}").json["stock_quantity"] == 5
    response = verify(admin_client, payment)
    assert response.status_code == 200, response.text
    paid = response.json
    assert paid["status"] == "paid" and paid["paid_at"] and paid["verified_by"]
    assert paid["order_balance"] == "0.00" and paid["order_payment_status"] == "paid"
    assert [entry["new_status"] for entry in paid["history"]] == ["pending", "paid"]
    assert admin_client.get(f"/api/admin/payments/{payment['id']}/history").status_code == 200
    assert verify(admin_client, payment).status_code == 409
    assert admin_client.get(f"/api/admin/inventory/{book['id']}").json["stock_quantity"] == 5
    for query in ({"search": payment["reference"]}, {"search": order["order_number"]},
                  {"search": order["customer_name"]}, {"status": "paid"},
                  {"method_id": bank["id"]}, {"currency": "UGX"}, {"order_id": order["id"]}):
        listed = admin_client.get("/api/admin/payments", query_string=query)
        assert listed.status_code == 200, listed.text
        assert [item["id"] for item in listed.json["items"]] == [payment["id"]]
        assert "customer_email" not in listed.json["items"][0]
    assert admin_client.get("/api/admin/payments/stats").json["total_paid_ugx"] == "20000.00"
    with Session(engine) as session:
        assert session.exec(select(Payment)).one().id == payment["id"]
        assert len(session.exec(select(PaymentStatusHistory)).all()) == 2


def test_partial_payments_failed_attempts_and_overpayment(admin_client, customer_record):
    order, _ = make_order(admin_client, customer_record)
    bank = method(admin_client)
    first = record(admin_client, order, bank["id"], amount="8000.00")
    assert verify(admin_client, first, reference="BANK-PART-1").status_code == 200
    totals = admin_client.get(f"/api/admin/orders/{order['id']}/payment-totals").json
    assert totals["net_paid"] == "8000.00" and totals["outstanding"] == "12000.00"
    assert admin_client.get(f"/api/admin/orders/{order['id']}").json["payment_status"] == "pending"
    too_large = admin_client.post("/api/admin/payments", json={
        "order_id": order["id"], "method_id": bank["id"], "currency": "UGX", "amount": "12000.01"})
    assert too_large.status_code == 409
    failed = record(admin_client, order, bank["id"], amount="12000.00")
    result = admin_client.patch(f"/api/admin/payments/{failed['id']}/status", json={"status": "failed", "reason": "Customer transfer failed"})
    assert result.status_code == 200 and result.json["status"] == "failed"
    assert admin_client.get(f"/api/admin/orders/{order['id']}/payment-totals").json["outstanding"] == "12000.00"
    second = record(admin_client, order, bank["id"], amount="12000.00")
    assert verify(admin_client, second, reference="BANK-PART-2").status_code == 200
    assert admin_client.get(f"/api/admin/orders/{order['id']}").json["payment_status"] == "paid"
    assert admin_client.patch(f"/api/admin/payments/{failed['id']}/status", json={"status": "processing", "reason": "Retry"}).status_code == 409


def test_two_pending_attempts_cannot_both_confirm(admin_client, customer_record):
    order, _ = make_order(admin_client, customer_record)
    bank = method(admin_client)
    first = record(admin_client, order, bank["id"])
    second = record(admin_client, order, bank["id"])
    assert verify(admin_client, first, reference="BANK-FIRST").status_code == 200
    blocked = verify(admin_client, second, reference="BANK-SECOND")
    assert blocked.status_code == 409
    assert admin_client.get(f"/api/admin/payments/{second['id']}").json["status"] == "pending"
    assert admin_client.get(f"/api/admin/orders/{order['id']}/payment-totals").json["gross_paid"] == "20000.00"
    assert admin_client.patch(f"/api/admin/payments/{second['id']}/status", json={
        "status": "cancelled", "reason": "Duplicate attempt"}).status_code == 200


def test_processing_payment_can_be_verified_but_not_reprocessed(admin_client, customer_record):
    order, _ = make_order(admin_client, customer_record)
    bank = method(admin_client)
    payment = record(admin_client, order, bank["id"])
    path = f"/api/admin/payments/{payment['id']}/status"
    processing = admin_client.patch(path, json={"status": "processing", "reason": "Awaiting bank confirmation"})
    assert processing.status_code == 200 and processing.json["status"] == "processing"
    assert admin_client.patch(path, json={"status": "processing", "reason": "Again"}).status_code == 409
    assert verify(admin_client, payment, reference="BANK-PROCESSING").status_code == 200
    assert admin_client.patch(path, json={"status": "failed", "reason": "Too late"}).status_code == 409
    assert admin_client.get(f"/api/admin/orders/{order['id']}").json["payment_status"] == "paid"


def test_failed_only_and_cash_collection(admin_client, customer_record):
    order, _ = make_order(admin_client, customer_record)
    bank = method(admin_client)
    failed = record(admin_client, order, bank["id"])
    assert admin_client.patch(f"/api/admin/payments/{failed['id']}/status", json={
        "status": "failed", "reason": "No transfer received"}).status_code == 200
    assert admin_client.get(f"/api/admin/orders/{order['id']}").json["payment_status"] == "failed"
    cash = method(admin_client, "cash_on_delivery")
    collected = record(admin_client, order, cash["id"])
    result = admin_client.post(f"/api/admin/payments/{collected['id']}/verify", json={
        "verification_notes": "Cash collected from customer at door"})
    assert result.status_code == 200, result.text
    assert result.json["provider_transaction_reference"] is None
    assert result.json["order_payment_status"] == "paid"
    refund = admin_client.post(f"/api/admin/payments/{collected['id']}/refunds", json={
        "amount": "20000.00", "currency": "UGX", "reason": "Customer returned item"})
    assert refund.status_code == 201, refund.text
    verified = admin_client.post(f"/api/admin/payments/refunds/{refund.json['id']}/verify", json={
        "verification_notes": "Cash refund handed to customer in person"})
    assert verified.status_code == 200, verified.text


@pytest.mark.parametrize("change, expected", [
    ({"amount": "0"}, 422), ({"amount": "-1"}, 422),
    ({"amount": "20000.01"}, 409), ({"currency": "USD"}, 422),
    ({"order_id": 99999}, 404), ({"method_id": 99999}, 404),
])
def test_invalid_payment_rejected(admin_client, customer_record, change, expected):
    order, _ = make_order(admin_client, customer_record)
    bank = method(admin_client)
    data = {"order_id": order["id"], "method_id": bank["id"],
            "amount": "20000.00", "currency": "UGX"} | change
    response = admin_client.post("/api/admin/payments", json=data)
    assert response.status_code == expected, response.text
    assert admin_client.get("/api/admin/payments").json["total"] == 0


def test_disabled_method_and_verification_evidence(admin_client, customer_record):
    order, _ = make_order(admin_client, customer_record)
    bank = method(admin_client)
    admin_client.patch(f"/api/admin/payments/methods/{bank['id']}/enabled", json={"is_enabled": False})
    response = admin_client.post("/api/admin/payments", json={
        "order_id": order["id"], "method_id": bank["id"], "currency": "UGX", "amount": "20000.00"})
    assert response.status_code == 409
    admin_client.patch(f"/api/admin/payments/methods/{bank['id']}/enabled", json={"is_enabled": True})
    payment = record(admin_client, order, bank["id"])
    no_reference = admin_client.post(f"/api/admin/payments/{payment['id']}/verify", json={
        "verification_notes": "Verified against bank statement"})
    assert no_reference.status_code == 422
    weak_evidence = admin_client.post(f"/api/admin/payments/{payment['id']}/verify", json={
        "verification_notes": "yes", "provider_transaction_reference": "BANK-001"})
    assert weak_evidence.status_code == 422
    assert verify(admin_client, payment).status_code == 200


def test_refund_partial_full_and_duplicate_protection(admin_client, customer_record, engine):
    order, _ = make_order(admin_client, customer_record)
    bank = method(admin_client)
    payment = record(admin_client, order, bank["id"])
    assert verify(admin_client, payment, reference="BANK-REFUND-1").status_code == 200
    path = f"/api/admin/payments/{payment['id']}/refunds"
    first = admin_client.post(path, json={"amount": "5000.00", "currency": "UGX", "reason": "Returned one item"})
    assert first.status_code == 201, first.text
    assert first.json["status"] == "pending"
    assert admin_client.get(f"/api/admin/orders/{order['id']}").json["payment_status"] == "paid"
    assert admin_client.post(path, json={"amount": "16000.00", "currency": "UGX", "reason": "Too much"}).status_code == 409
    verified = admin_client.post(f"/api/admin/payments/refunds/{first.json['id']}/verify", json={
        "provider_refund_reference": "BANK-R1", "verification_notes": "Refund confirmed on statement"})
    assert verified.status_code == 200, verified.text
    assert verified.json["status"] == "completed"
    assert admin_client.post(f"/api/admin/payments/refunds/{first.json['id']}/verify", json={
        "provider_refund_reference": "BANK-R1", "verification_notes": "Refund confirmed on statement"}).status_code == 409
    assert admin_client.get(f"/api/admin/orders/{order['id']}").json["payment_status"] == "partially_refunded"
    assert admin_client.get(f"/api/admin/orders/{order['id']}/payment-totals").json["net_paid"] == "15000.00"
    second = admin_client.post(path, json={"amount": "15000.00", "currency": "UGX", "reason": "Remaining refund"})
    assert second.status_code == 201, second.text
    assert admin_client.post(f"/api/admin/payments/refunds/{second.json['id']}/verify", json={
        "provider_refund_reference": "BANK-R2", "verification_notes": "Refund confirmed on statement"}).status_code == 200
    detail = admin_client.get(f"/api/admin/payments/{payment['id']}").json
    assert detail["status"] == "refunded" and detail["refundable_amount"] == "0.00"
    assert detail["order_payment_status"] == "refunded"
    assert admin_client.get("/api/admin/payments/stats").json["refunded_ugx"] == "20000.00"
    assert admin_client.get("/api/admin/payments/refunds", query_string={"payment_id": payment["id"]}).json["total"] == 2
    with Session(engine) as session:
        assert len(session.exec(select(PaymentRefund)).all()) == 2


def test_refund_validation_failure_and_release(admin_client, customer_record):
    order, _ = make_order(admin_client, customer_record)
    bank = method(admin_client)
    payment = record(admin_client, order, bank["id"])
    assert verify(admin_client, payment).status_code == 200
    url = f"/api/admin/payments/{payment['id']}/refunds"
    assert admin_client.post(url, json={"amount": "1", "currency": "USD", "reason": "Wrong currency"}).status_code == 422
    assert admin_client.post(url, json={"amount": "0", "currency": "UGX", "reason": "Zero"}).status_code == 422
    pending = admin_client.post(url, json={"amount": "20000.00", "currency": "UGX", "reason": "Customer return"})
    assert pending.status_code == 201
    no_evidence = admin_client.post(f"/api/admin/payments/refunds/{pending.json['id']}/verify", json={
        "verification_notes": "Refund checked manually"})
    assert no_evidence.status_code == 422
    failed = admin_client.patch(f"/api/admin/payments/refunds/{pending.json['id']}/status", json={
        "status": "failed", "reason": "Bank rejected transfer"})
    assert failed.status_code == 200
    assert admin_client.patch(f"/api/admin/payments/refunds/{pending.json['id']}/status", json={
        "status": "cancelled", "reason": "Again"}).status_code == 409
    assert admin_client.get(f"/api/admin/payments/{payment['id']}").json["refundable_amount"] == "20000.00"
    assert admin_client.post(url, json={"amount": "20000.00", "currency": "UGX", "reason": "New attempt"}).status_code == 201


def test_duplicate_transaction_and_refund_references_rejected(admin_client, customer_record):
    order, _ = make_order(admin_client, customer_record)
    bank = method(admin_client)
    first = record(admin_client, order, bank["id"], amount="10000.00")
    assert verify(admin_client, first, reference="BANK-UNIQUE").status_code == 200
    second = record(admin_client, order, bank["id"], amount="10000.00")
    assert verify(admin_client, second, reference="BANK-UNIQUE").status_code == 409
    assert verify(admin_client, second, reference="BANK-OTHER").status_code == 200
    path = f"/api/admin/payments/{first['id']}/refunds"
    refund = admin_client.post(path, json={"amount": "2000.00", "currency": "UGX",
                                           "reason": "Return", "provider_refund_reference": "BANK-R-UNIQUE"})
    assert refund.status_code == 201
    assert admin_client.post(path, json={"amount": "1000.00", "currency": "UGX",
        "reason": "Another return", "provider_refund_reference": "BANK-R-UNIQUE"}).status_code == 409
    assert admin_client.post(f"/api/admin/payments/refunds/{refund.json['id']}/verify", json={
        "verification_notes": "Refund processed and checked against bank"}).status_code == 200
    another = admin_client.post(path, json={"amount": "1000.00", "currency": "UGX", "reason": "Another return"})
    assert another.status_code == 201
    assert admin_client.post(f"/api/admin/payments/refunds/{another.json['id']}/verify", json={
        "provider_refund_reference": "BANK-R-UNIQUE", "verification_notes": "Checked with bank"}).status_code == 409


def test_order_patch_respects_payment_ledger(admin_client, customer_record):
    order, _ = make_order(admin_client, customer_record)
    bank = method(admin_client)
    payment = record(admin_client, order, bank["id"], amount="10000.00")
    assert verify(admin_client, payment).status_code == 200
    assert admin_client.patch(f"/api/admin/orders/{order['id']}", json={"payment_status": "paid"}).status_code == 422
    assert admin_client.patch(f"/api/admin/orders/{order['id']}", json={"discount_amount": "15000.00"}).status_code == 409
    raised = admin_client.patch(f"/api/admin/orders/{order['id']}", json={"shipping_fee": "2000.00"})
    assert raised.status_code == 200, raised.text
    assert raised.json["total_amount"] == "22000.00" and raised.json["payment_status"] == "pending"


def test_admin_only_payment_routes(client, signed_in, admin_client, customer_record):
    order, _ = make_order(admin_client, customer_record)
    bank = method(admin_client)
    customer_client, _ = signed_in("customer")
    data = {"order_id": order["id"], "method_id": bank["id"], "amount": "100.00", "currency": "UGX"}
    for test_client in (client, customer_client):
        for path in ("/api/admin/payments", "/api/admin/payments/methods", "/api/admin/payments/stats", "/api/admin/payments/refunds"):
            assert test_client.get(path).status_code in {401, 403}
        assert test_client.post("/api/admin/payments", json=data).status_code in {401, 403}
    assert admin_client.get("/api/admin/payments").json["total"] == 0


def test_payment_cookie_session_requires_csrf(client, admin_client, customer_record):
    order, _ = make_order(admin_client, customer_record)
    bank = method(admin_client)
    token = admin_client.environ_base["HTTP_AUTHORIZATION"].removeprefix("Bearer ")
    cookie_client = client.application.test_client()
    cookie_client.set_cookie(SESSION_COOKIE_NAME, token)
    csrf = issue_csrf_token(token)
    cookie_client.set_cookie(CSRF_COOKIE_NAME, csrf)
    data = {"order_id": order["id"], "method_id": bank["id"], "amount": "100.00", "currency": "UGX"}
    assert cookie_client.post("/api/admin/payments", json=data).status_code == 403
    assert cookie_client.post("/api/admin/payments", json=data, headers={"X-CSRF-Token": csrf}).status_code == 201


def test_gateway_contracts_never_fake_success():
    request = GatewayPaymentRequest("PAY-1", Decimal("10.00"), "UGX", "https://example.org/return")
    refund = GatewayRefundRequest("PAY-1", "REF-1", Decimal("5.00"), "UGX")
    for adapter_type in (MTNAdapter, AirtelAdapter, PesapalAdapter, FlutterwaveAdapter):
        gateway = get_gateway(adapter_type.provider)
        with pytest.raises(GatewayNotConfigured):
            gateway.initiate_payment(request)
        with pytest.raises(GatewayNotConfigured):
            gateway.check_status("transaction")
        with pytest.raises(GatewayNotConfigured):
            gateway.verify_callback(b"{}", {})
        with pytest.raises(GatewayNotConfigured):
            gateway.handle_callback(b"{}", {})
        with pytest.raises(GatewayNotConfigured):
            gateway.process_refund(refund)

    class MockProvider:
        provider = "mock"
        def initiate_payment(self, value):
            return GatewayResult(provider_reference=value.payment_reference, status="pending")
        def check_status(self, reference):
            return GatewayResult(provider_reference=reference, status="pending")
        def verify_callback(self, body, headers):
            return headers.get("X-Test-Signature") == "valid"
        def handle_callback(self, body, headers):
            if not self.verify_callback(body, headers):
                raise ValueError("Bad signature")
            return GatewayResult(provider_reference="mock-1", status="paid")
        def process_refund(self, value):
            return GatewayResult(provider_reference=value.refund_reference, status="pending")

    mocked = MockProvider()
    assert mocked.initiate_payment(request).status == "pending"
    assert mocked.verify_callback(b"{}", {"X-Test-Signature": "valid"})
    assert mocked.process_refund(refund).provider_reference == "REF-1"
