import assert from "node:assert/strict";
import test from "node:test";
import {
  changePaymentStatus, createPaymentMethod, getPayment, listPaymentMethods, listPayments,
  orderPaymentTotals, recordPayment, recordRefund, setPaymentMethodEnabled, verifyPayment, verifyRefund,
} from "../frontend/src/services/paymentService.js";

test("payment list sends credentials, filters and pagination", async (t) => {
  const calls = t.mock.method(globalThis, "fetch", async () => Response.json({ items: [], total: 0 }));
  await listPayments({ search: "Selam", orderId: 4, status: "pending", methodId: 2,
    currency: "UGX", dateFrom: "2026-01-01", dateTo: "2026-01-31", page: 3 });
  const [url, options] = calls.mock.calls[0].arguments;
  const parsed = new URL(url);
  assert.equal(parsed.pathname, "/api/admin/payments");
  assert.equal(parsed.searchParams.get("search"), "Selam");
  assert.equal(parsed.searchParams.get("order_id"), "4");
  assert.equal(parsed.searchParams.get("status"), "pending");
  assert.equal(parsed.searchParams.get("method_id"), "2");
  assert.equal(parsed.searchParams.get("currency"), "UGX");
  assert.equal(parsed.searchParams.get("date_from"), "2026-01-01");
  assert.equal(parsed.searchParams.get("date_to"), "2026-01-31");
  assert.equal(parsed.searchParams.get("page"), "3");
  assert.equal(options.credentials, "include");
  await getPayment(8);
  await listPaymentMethods();
  await orderPaymentTotals(4);
  assert.equal(new URL(calls.mock.calls[1].arguments[0]).pathname, "/api/admin/payments/8");
  assert.equal(new URL(calls.mock.calls[2].arguments[0]).pathname, "/api/admin/payments/methods");
  assert.equal(new URL(calls.mock.calls[3].arguments[0]).pathname, "/api/admin/orders/4/payment-totals");
});

test("payment, refund and method writes carry CSRF", async (t) => {
  const previous = globalThis.document;
  globalThis.document = { cookie: "meadi_csrf=abc%2F123" };
  t.after(() => { globalThis.document = previous; });
  const calls = t.mock.method(globalThis, "fetch", async () => Response.json({ id: 8 }));
  await recordPayment({ order_id: 4, amount: "10.00", currency: "UGX", method_id: 2 });
  await verifyPayment(8, { provider_transaction_reference: "BANK-1", verification_notes: "Checked receipt" });
  await changePaymentStatus(8, { status: "failed", reason: "Transfer failed" });
  await recordRefund(8, { amount: "5.00", currency: "UGX", reason: "Return" });
  await verifyRefund(3, { provider_refund_reference: "R-1", verification_notes: "Checked refund" });
  await setPaymentMethodEnabled(2, false);
  await createPaymentMethod({ code: "new_method", name: "New method", provider: "manual", method_type: "bank_transfer" });
  for (const call of calls.mock.calls) {
    assert.equal(call.arguments[1].credentials, "include");
    assert.equal(call.arguments[1].headers["X-CSRF-Token"], "abc/123");
  }
  assert.equal(new URL(calls.mock.calls[4].arguments[0]).pathname, "/api/admin/payments/refunds/3/verify");
  assert.deepEqual(JSON.parse(calls.mock.calls[5].arguments[1].body), { is_enabled: false });
});

test("payment validation errors are readable and not retried", async (t) => {
  const previous = globalThis.document;
  globalThis.document = { cookie: "" };
  t.after(() => { globalThis.document = previous; });
  const calls = t.mock.method(globalThis, "fetch", async () => Response.json(
    { detail: { json: { amount: ["Must be greater than zero"] } } }, { status: 422 }));
  await assert.rejects(recordPayment({}), (error) => {
    assert.equal(error.status, 422);
    assert.equal(error.fields.amount, "Must be greater than zero");
    return true;
  });
  assert.equal(calls.mock.callCount(), 1);
});
