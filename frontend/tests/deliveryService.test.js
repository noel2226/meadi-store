import assert from "node:assert/strict";
import test from "node:test";
import { changeDeliveryStatus, createDelivery, createDeliveryProvider, deleteDeliveryProvider, getDelivery,
  listDeliveries, listDeliveryProviders, updateDelivery, updateDeliveryProvider } from "../src/services/deliveryService.js";
import { addressPayload, nextDeliveryStatuses } from "../src/features/admin/deliveryView.js";

test("delivery listing sends search, filters, sort and pagination with cookies", async (t) => {
  const calls = t.mock.method(globalThis, "fetch", async () => Response.json({ items: [], total: 0 }));
  await listDeliveries({ search: "Selam", status: "shipped", providerId: 3, dateFrom: "2026-01-01", dateTo: "2026-02-01", sortBy: "status", sortDirection: "asc", page: 2 });
  const [url, options] = calls.mock.calls[0].arguments;
  const parsed = new URL(url);
  assert.equal(parsed.pathname, "/api/admin/deliveries");
  assert.equal(parsed.searchParams.get("search"), "Selam");
  assert.equal(parsed.searchParams.get("status"), "shipped");
  assert.equal(parsed.searchParams.get("provider_id"), "3");
  assert.equal(parsed.searchParams.get("date_from"), "2026-01-01");
  assert.equal(parsed.searchParams.get("date_to"), "2026-02-01");
  assert.equal(parsed.searchParams.get("sort_by"), "status");
  assert.equal(parsed.searchParams.get("sort_direction"), "asc");
  assert.equal(parsed.searchParams.get("page"), "2");
  assert.equal(options.credentials, "include");
  assert.equal(options.method, "GET");
  await getDelivery(7);
  assert.equal(new URL(calls.mock.calls[1].arguments[0]).pathname, "/api/admin/deliveries/7");
});

test("delivery and provider writes include cookies, CSRF, method and request body", async (t) => {
  const previous = globalThis.document;
  globalThis.document = { cookie: "meadi_csrf=token%2Fone" };
  t.after(() => { globalThis.document = previous; });
  const calls = t.mock.method(globalThis, "fetch", async () => Response.json({ id: 7 }));
  await createDelivery({ order_id: 5, provider_id: 2, address_snapshot: { recipient_name: "Selam", city: "Kampala" },
    shipping_fee: "5.00", currency: "UGX", administrator_notes: "Handle carefully" });
  await updateDelivery(7, { tracking_number: "TRACK7" });
  await changeDeliveryStatus(7, { status: "shipped", reason: null });
  await listDeliveryProviders();
  await createDeliveryProvider({ code: "local", name: "Local", provider_type: "local" });
  await updateDeliveryProvider(2, { is_enabled: false });
  await deleteDeliveryProvider(2);
  const paths = calls.mock.calls.map((call) => new URL(call.arguments[0]).pathname);
  assert.deepEqual(paths, ["/api/admin/deliveries", "/api/admin/deliveries/7", "/api/admin/deliveries/7/status",
    "/api/admin/delivery-providers", "/api/admin/delivery-providers", "/api/admin/delivery-providers/2", "/api/admin/delivery-providers/2"]);
  for (const index of [0, 1, 2, 4, 5, 6]) {
    const options = calls.mock.calls[index].arguments[1];
    assert.equal(options.credentials, "include");
    assert.equal(options.headers["X-CSRF-Token"], "token/one");
  }
  assert.equal(calls.mock.calls[6].arguments[1].method, "DELETE");
  assert.equal(JSON.parse(calls.mock.calls[0].arguments[1].body).address_snapshot.city, "Kampala");
  assert.equal(JSON.parse(calls.mock.calls[0].arguments[1].body).administrator_notes, "Handle carefully");
  assert.equal(JSON.parse(calls.mock.calls[1].arguments[1].body).tracking_number, "TRACK7");
});

test("a referenced provider is reported as disabled, and authorization errors remain visible", async (t) => {
  const previous = globalThis.document;
  globalThis.document = { cookie: "meadi_csrf=abc" };
  t.after(() => { globalThis.document = previous; });
  const calls = t.mock.method(globalThis, "fetch", async () => Response.json({ deleted: false, provider: { id: 2, is_enabled: false } }));
  const result = await deleteDeliveryProvider(2);
  assert.equal(result.deleted, false);
  assert.equal(result.provider.is_enabled, false);
  calls.mock.mockImplementation(async () => Response.json({ detail: "Administrator access required" }, { status: 403 }));
  await assert.rejects(createDeliveryProvider({}), (error) => error.status === 403 && /Administrator/.test(error.message));
  assert.equal(calls.mock.callCount(), 2);
});

test("delivery validation and network failures surface errors without retry", async (t) => {
  const previous = globalThis.document;
  globalThis.document = { cookie: "" };
  t.after(() => { globalThis.document = previous; });
  const calls = t.mock.method(globalThis, "fetch", async () => Response.json({ detail: { json: { tracking_number: ["Invalid tracking number"] } } }, { status: 422 }));
  await assert.rejects(updateDelivery(2, { tracking_number: "" }), (error) => {
    assert.equal(error.status, 422);
    assert.equal(error.fields.tracking_number, "Invalid tracking number");
    return true;
  });
  assert.equal(calls.mock.callCount(), 1);
  calls.mock.mockImplementation(async () => { throw new TypeError("network"); });
  await assert.rejects(listDeliveries(), /Cannot reach the Meadi Store server/);
  assert.equal(calls.mock.callCount(), 2);
});

test("the status chooser offers only permitted next states, including failed retry", () => {
  assert.deepEqual(nextDeliveryStatuses("pending"), ["preparing", "cancelled"]);
  assert.deepEqual(nextDeliveryStatuses("failed", null), ["preparing", "cancelled"]);
  assert.deepEqual(nextDeliveryStatuses("failed", "2026-01-01T00:00:00Z"), ["in_transit", "out_for_delivery", "returned"]);
  assert.deepEqual(nextDeliveryStatuses("delivered"), []);
  assert.deepEqual(nextDeliveryStatuses("returned"), []);
  assert.deepEqual(nextDeliveryStatuses("cancelled"), []);
});

test("delivery address payload clears empty optional fields without changing the original", () => {
  const address = { recipient_name: "Selam", district: "   ", postal_code: " 123 " };
  assert.deepEqual(addressPayload(address), { recipient_name: "Selam", district: null, postal_code: "123" });
  assert.equal(address.district, "   ");
});
