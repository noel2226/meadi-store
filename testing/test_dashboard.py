"""Administrator dashboard summaries on an isolated migrated database."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlmodel import Session

from app.models.order import Order
from app.models.payment import Payment, PaymentRefund


def test_empty_summary_and_admin_authorization(client, admin_client, signed_in):
    assert client.get("/api/admin/dashboard/summary").status_code in {401, 403}
    assert client.get("/api/admin/dashboard/me").status_code in {401, 403}
    customer_client, _ = signed_in("customer")
    assert customer_client.get("/api/admin/dashboard/summary").status_code == 403
    assert customer_client.get("/api/admin/dashboard/me").status_code == 403
    response = admin_client.get("/api/admin/dashboard/summary")
    assert response.status_code == 200, response.text
    data = response.json
    assert data["books"] == {"total": 0, "active": 0, "low_stock": 0, "out_of_stock": 0}
    for section in ("orders", "payments", "deliveries"):
        assert data[section]["total"] == 0
        assert all(value == 0 for value in data[section]["by_status"].values())
    assert data["customers"]["total"] == 0
    assert data["sales"]["net_sales"] == {"UGX": "0.00", "USD": "0.00"}
    assert data["sales"]["outstanding"] == {"UGX": "0.00", "USD": "0.00"}
    assert len(data["daily_trend"]) == 7
    assert data["recent_activity"] == []
    thirty = admin_client.get("/api/admin/dashboard/summary?days=30")
    assert thirty.status_code == 200, thirty.text
    assert thirty.json["period_days"] == 30
    assert len(thirty.json["daily_trend"]) == 30
    assert admin_client.get("/api/admin/dashboard/summary?days=8").status_code == 422
    identity = admin_client.get("/api/admin/dashboard/me")
    assert identity.status_code == 200
    assert set(identity.json) == {"email", "username"}
    assert identity.headers["Cache-Control"] == "no-store"


def _book_order(admin_client, customer_record, slug, currency="UGX", stock=5):
    book = admin_client.post("/api/books", json={
        "slug": slug, "title_en": slug, "title_ti": "መጽሓፍ", "author_en": "Selam", "author_ti": "ሰላም",
        "description_en": "A story", "description_ti": "ታሪኽ", "book_format": "physical", "category": "fiction",
        "price_ugx": "20000.00", "price_usd": "6.50", "stock_quantity": stock,
    })
    assert book.status_code == 201, book.text
    customer_id, address_id = customer_record
    order = admin_client.post("/api/admin/orders", json={
        "customer_id": customer_id, "shipping_address_id": address_id, "billing_address_id": address_id,
        "currency": currency, "items": [{"book_id": book.json["id"], "quantity": 1}],
    })
    assert order.status_code == 201, order.text
    return book.json, order.json


def test_dashboard_counts_money_activity_and_period(admin_client, customer_record, engine):
    low_book, ugx_order = _book_order(admin_client, customer_record, "dashboard-low", stock=2)
    empty_book, usd_order = _book_order(admin_client, customer_record, "dashboard-empty", "USD", 1)
    assert admin_client.post(f"/api/admin/inventory/{empty_book['id']}/adjust", json={
        "action": "set", "quantity": 0, "reason": "stock_count"}).status_code == 200
    methods = admin_client.get("/api/admin/payments/methods").json
    method = next(row for row in methods if row["code"] == "bank_transfer")
    payment = admin_client.post("/api/admin/payments", json={
        "order_id": ugx_order["id"], "method_id": method["id"], "amount": "10000.00", "currency": "UGX"})
    assert payment.status_code == 201, payment.text
    assert admin_client.post(f"/api/admin/payments/{payment.json['id']}/verify", json={
        "provider_transaction_reference": "DASH-UGX-1", "verification_notes": "Verified against bank statement"}).status_code == 200
    refund = admin_client.post(f"/api/admin/payments/{payment.json['id']}/refunds", json={
        "amount": "2000.00", "currency": "UGX", "reason": "Customer return"})
    assert refund.status_code == 201, refund.text
    assert admin_client.post(f"/api/admin/payments/refunds/{refund.json['id']}/verify", json={
        "provider_refund_reference": "DASH-REFUND-1",
        "verification_notes": "Refund confirmed against bank statement"}).status_code == 200
    for status in ("confirmed", "processing", "ready_for_shipment"):
        assert admin_client.patch(f"/api/admin/orders/{ugx_order['id']}/status", json={"status": status}).status_code == 200
    provider = next(row for row in admin_client.get("/api/admin/delivery-providers").json if row["code"] == "local_delivery")
    delivery = admin_client.post("/api/admin/deliveries", json={
        "order_id": ugx_order["id"], "provider_id": provider["id"]})
    assert delivery.status_code == 201, delivery.text
    assert admin_client.patch(f"/api/admin/deliveries/{delivery.json['id']}/status", json={"status": "preparing"}).status_code == 200
    data = admin_client.get("/api/admin/dashboard/summary").json
    assert data["books"] == {"total": 2, "active": 2, "low_stock": 1, "out_of_stock": 1}
    assert data["customers"]["total"] == 1
    assert data["orders"]["total"] == 2
    assert data["orders"]["by_status"]["ready_for_shipment"] == 1
    assert data["orders"]["by_status"]["pending"] == 1
    assert data["payments"]["by_status"]["partially_refunded"] == 1
    assert data["deliveries"]["by_status"]["preparing"] == 1
    assert data["sales"]["gross_paid"] == {"UGX": "10000.00", "USD": "0.00"}
    assert data["sales"]["completed_refunds"] == {"UGX": "2000.00", "USD": "0.00"}
    assert data["sales"]["net_sales"] == {"UGX": "8000.00", "USD": "0.00"}
    assert data["sales"]["outstanding"] == {"UGX": "12000.00", "USD": "6.50"}
    assert sum(Decimal(day["sales"]["UGX"]) for day in data["daily_trend"]) == Decimal("8000.00")
    assert sum(day["orders"] for day in data["daily_trend"]) == 2
    assert len(data["recent_orders"]) == 2 and len(data["recent_payments"]) == 1
    assert len(data["recent_deliveries"]) == 1
    assert {entry["status"] for entry in data["inventory_alerts"]} == {"low_stock", "out_of_stock"}
    assert {event["kind"] for event in data["recent_activity"]} >= {"order", "payment", "stock", "delivery", "customer"}
    assert data["recent_orders"][0]["currency"] in {"UGX", "USD"}
    assert data["recent_payments"][0]["method_name"] == method["name"]
    # Historical ledger entries remain in all-time totals but leave a shorter trend window.
    old = datetime.now(UTC) - timedelta(days=12)
    with Session(engine) as session:
        row = session.get(Payment, payment.json["id"])
        row.paid_at = old
        session.add(row)
        refund_row = session.get(PaymentRefund, refund.json["id"])
        refund_row.verified_at = old
        session.add(refund_row)
        old_order = session.get(Order, usd_order["id"])
        old_order.created_at = old
        session.add(old_order)
        session.commit()
    seven = admin_client.get("/api/admin/dashboard/summary?days=7").json
    thirty = admin_client.get("/api/admin/dashboard/summary?days=30").json
    assert seven["sales"]["net_sales"] == thirty["sales"]["net_sales"]
    assert sum(Decimal(day["sales"]["UGX"]) for day in seven["daily_trend"]) == 0
    assert sum(Decimal(day["sales"]["UGX"]) for day in thirty["daily_trend"]) == Decimal("8000.00")
    assert sum(day["orders"] for day in seven["daily_trend"]) == 1
    assert sum(day["orders"] for day in thirty["daily_trend"]) == 2
    assert sum(event["kind"] == "order" for event in seven["recent_activity"]) == 1
    assert sum(event["kind"] == "order" for event in thirty["recent_activity"]) == 2


def test_outstanding_uses_one_balance_per_order_and_ignores_cancelled(admin_client, customer_record):
    _, order = _book_order(admin_client, customer_record, "dashboard-split")
    _, cancelled = _book_order(admin_client, customer_record, "dashboard-cancelled")
    assert admin_client.patch(f"/api/admin/orders/{cancelled['id']}/status", json={
        "status": "cancelled"}).status_code == 200
    method = next(row for row in admin_client.get("/api/admin/payments/methods").json
                  if row["code"] == "bank_transfer")
    for amount, reference in (("8000.00", "DASH-SPLIT-1"), ("12000.00", "DASH-SPLIT-2")):
        payment = admin_client.post("/api/admin/payments", json={
            "order_id": order["id"], "method_id": method["id"], "amount": amount, "currency": "UGX"})
        assert payment.status_code == 201, payment.text
        verified = admin_client.post(f"/api/admin/payments/{payment.json['id']}/verify", json={
            "provider_transaction_reference": reference,
            "verification_notes": "Verified against bank statement"})
        assert verified.status_code == 200, verified.text
        if amount == "8000.00":
            first_payment_id = payment.json["id"]
    refund = admin_client.post(f"/api/admin/payments/{first_payment_id}/refunds", json={
        "amount": "3000.00", "currency": "UGX", "reason": "Customer return"})
    assert refund.status_code == 201, refund.text
    assert admin_client.post(f"/api/admin/payments/refunds/{refund.json['id']}/verify", json={
        "provider_refund_reference": "DASH-SPLIT-REFUND",
        "verification_notes": "Refund confirmed against bank statement"}).status_code == 200
    data = admin_client.get("/api/admin/dashboard/summary").json
    assert data["sales"]["gross_paid"]["UGX"] == "20000.00"
    assert data["sales"]["completed_refunds"]["UGX"] == "3000.00"
    assert data["sales"]["net_sales"]["UGX"] == "17000.00"
    assert data["sales"]["outstanding"]["UGX"] == "3000.00"
    assert data["orders"]["by_status"]["cancelled"] == 1
