import assert from "node:assert/strict";
import test from "node:test";
import { changeOrderStatus, createOrder, getOrder, listOrders, updateOrder } from "../frontend/src/services/orderService.js";

test("order listing sends credentialed filters and pagination", async (t) => {
  const calls = t.mock.method(globalThis, "fetch", async () => Response.json({ items: [], total: 0 }));
  await listOrders({ search: "Selam", status: "pending", paymentStatus: "unpaid", dateFrom: "2026-01-01",
    dateTo: "2026-01-31", customerId: 7, page: 2 });
  const [url, options] = calls.mock.calls[0].arguments;
  const parsed = new URL(url);
  assert.equal(parsed.pathname, "/api/admin/orders");
  assert.equal(parsed.searchParams.get("search"), "Selam");
  assert.equal(parsed.searchParams.get("status"), "pending");
  assert.equal(parsed.searchParams.get("payment_status"), "unpaid");
  assert.equal(parsed.searchParams.get("date_from"), "2026-01-01");
  assert.equal(parsed.searchParams.get("date_to"), "2026-01-31");
  assert.equal(parsed.searchParams.get("customer_id"), "7");
  assert.equal(parsed.searchParams.get("page"), "2");
  assert.equal(options.credentials, "include");
  await getOrder(12);
  assert.equal(new URL(calls.mock.calls[1].arguments[0]).pathname, "/api/admin/orders/12");
});

test("order writes carry CSRF and return parsed responses", async (t) => {
  const previous = globalThis.document;
  globalThis.document = { cookie: "meadi_csrf=abc%2F123" };
  t.after(() => { globalThis.document = previous; });
  const calls = t.mock.method(globalThis, "fetch", async () => Response.json({ id: 12 }));
  assert.equal((await createOrder({ customer_id: 7 })).id, 12);
  await updateOrder(12, { administrator_notes: "Call first" });
  await changeOrderStatus(12, "confirmed");
  for (const call of calls.mock.calls) {
    assert.equal(call.arguments[1].credentials, "include");
    assert.equal(call.arguments[1].headers["X-CSRF-Token"], "abc/123");
  }
  assert.deepEqual(JSON.parse(calls.mock.calls[2].arguments[1].body), { status: "confirmed" });
  assert.equal(new URL(calls.mock.calls[2].arguments[0]).pathname, "/api/admin/orders/12/status");
});

test("order validation failures are surfaced without retry", async (t) => {
  const previous = globalThis.document;
  globalThis.document = { cookie: "" };
  t.after(() => { globalThis.document = previous; });
  const calls = t.mock.method(globalThis, "fetch", async () => Response.json(
    { detail: { json: { items: ["Select a book"] } } }, { status: 422 }));
  await assert.rejects(createOrder({}), (error) => {
    assert.equal(error.status, 422);
    assert.equal(error.fields.items, "Select a book");
    return true;
  });
  assert.equal(calls.mock.callCount(), 1);
});
