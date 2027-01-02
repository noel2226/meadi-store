import assert from "node:assert/strict";
import test from "node:test";
import {
  cancelCustomerOrder, getCheckoutOptions, getCustomerOrder, getCustomerOrderTracking,
  listCustomerOrders, placeCustomerOrder,
} from "../src/services/customerAccountService.js";

test("checkout and customer order APIs use credentialed session cookies and CSRF", async (t) => {
  const previous = globalThis.document;
  globalThis.document = { cookie: "meadi_csrf=checkout%2Fcsrf" };
  t.after(() => { globalThis.document = previous; });
  const calls = t.mock.method(globalThis, "fetch", async (_url, options) => {
    assert.equal(options.credentials, "include");
    return Response.json({ delivery_options: [], payment_methods: [] });
  });
  await getCheckoutOptions("USD");
  await placeCustomerOrder({ idempotency_key: "checkout-test-key-1234" });
  await listCustomerOrders();
  await getCustomerOrder("MEA-123");
  await getCustomerOrderTracking("MEA-123");
  await cancelCustomerOrder("MEA-123");
  const paths = calls.mock.calls.map((call) => new URL(call.arguments[0]).pathname);
  assert.deepEqual(paths, ["/api/customer/checkout/options", "/api/customer/orders", "/api/customer/orders", "/api/customer/orders/MEA-123", "/api/customer/orders/MEA-123/tracking", "/api/customer/orders/MEA-123/cancel"]);
  assert.equal(new URL(calls.mock.calls[0].arguments[0]).searchParams.get("currency"), "USD");
  assert.equal(calls.mock.calls[1].arguments[1].headers["X-CSRF-Token"], "checkout/csrf");
  assert.equal(calls.mock.calls[5].arguments[1].headers["X-CSRF-Token"], "checkout/csrf");
});

test("order submission preserves server errors for stock and configuration failures", async (t) => {
  const previous = globalThis.document;
  globalThis.document = { cookie: "" };
  t.after(() => { globalThis.document = previous; });
  t.mock.method(globalThis, "fetch", async () => Response.json({ detail: "Selected delivery method has no configured fee." }, { status: 409 }));
  await assert.rejects(placeCustomerOrder({}), (error) => error.status === 409 && /configured fee/.test(error.message));
});
