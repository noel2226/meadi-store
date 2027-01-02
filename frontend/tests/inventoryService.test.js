import assert from "node:assert/strict";
import test from "node:test";
import {
  adjustInventory, getBookInventory, getInventory, getInventoryMovements,
  updateLowStockThreshold,
} from "../src/services/inventoryService.js";

function sessionCookie(t) {
  const previous = globalThis.document;
  globalThis.document = { cookie: "prefs=en; meadi_csrf=a%2Fb" };
  t.after(() => { globalThis.document = previous; });
}

test("inventory reads include cookies, search and stock status", async (t) => {
  const calls = t.mock.method(globalThis, "fetch", async (url, options) => {
    assert.equal(options.method, "GET");
    assert.equal(options.credentials, "include");
    return Response.json([{ book_id: 4, stock_quantity: 0 }]);
  });
  assert.equal((await getInventory({ search: "መጽሓፍ", status: "out_of_stock" }))[0].book_id, 4);
  assert.equal(new URL(calls.mock.calls[0].arguments[0]).pathname, "/api/admin/inventory");
  assert.equal(new URL(calls.mock.calls[0].arguments[0]).searchParams.get("search"), "መጽሓፍ");
  assert.equal(new URL(calls.mock.calls[0].arguments[0]).searchParams.get("status"), "out_of_stock");
  await getBookInventory(4);
  assert.equal(new URL(calls.mock.calls[1].arguments[0]).pathname, "/api/admin/inventory/4");
});

test("movements support book filtering and pagination", async (t) => {
  t.mock.method(globalThis, "fetch", async (url) => {
    const parsed = new URL(url);
    assert.equal(parsed.pathname, "/api/admin/inventory/movements");
    assert.equal(parsed.searchParams.get("book_id"), "4");
    assert.equal(parsed.searchParams.get("offset"), "20");
    assert.equal(parsed.searchParams.get("limit"), "20");
    return Response.json({ items: [], total: 0 });
  });
  assert.deepEqual(await getInventoryMovements({ bookId: 4, offset: 20 }), { items: [], total: 0 });
});

test("adjustment and threshold requests include JSON and the session CSRF token", async (t) => {
  sessionCookie(t);
  const calls = t.mock.method(globalThis, "fetch", async (_, options) => {
    assert.equal(options.credentials, "include");
    assert.equal(options.headers["Content-Type"], "application/json");
    assert.equal(options.headers["X-CSRF-Token"], "a/b");
    return Response.json({ book_id: 4, stock_quantity: 12 });
  });
  const change = { action: "increase", quantity: 2, reason: "Delivery", notes: "Box 1" };
  assert.equal((await adjustInventory(4, change)).stock_quantity, 12);
  assert.equal(new URL(calls.mock.calls[0].arguments[0]).pathname, "/api/admin/inventory/4/adjust");
  assert.deepEqual(JSON.parse(calls.mock.calls[0].arguments[1].body), change);
  assert.equal(calls.mock.calls[0].arguments[1].method, "POST");
  await updateLowStockThreshold(4, 8);
  assert.equal(new URL(calls.mock.calls[1].arguments[0]).pathname, "/api/admin/inventory/4/threshold");
  assert.deepEqual(JSON.parse(calls.mock.calls[1].arguments[1].body), { low_stock_threshold: 8 });
  assert.equal(calls.mock.calls[1].arguments[1].method, "PATCH");
});

test("backend errors retain field messages and a failed write is not retried", async (t) => {
  sessionCookie(t);
  const fetchMock = t.mock.method(globalThis, "fetch", async () =>
    Response.json({ detail: { json: { quantity: ["Must be nonnegative"] } } }, { status: 422 }));
  await assert.rejects(adjustInventory(4, { action: "decrease", quantity: -1, reason: "Error" }), (error) => {
    assert.equal(error.status, 422);
    assert.equal(error.fields.quantity, "Must be nonnegative");
    return true;
  });
  assert.equal(fetchMock.mock.callCount(), 1);
});

test("network and non-JSON server errors are readable", async (t) => {
  const fetchMock = t.mock.method(globalThis, "fetch", async () => new Response("Unavailable", { status: 503 }));
  await assert.rejects(getInventory(), /status 503/);
  fetchMock.mock.mockImplementation(async () => { throw new TypeError("offline"); });
  await assert.rejects(getInventory(), /Cannot reach the Meadi Store server/);
});
