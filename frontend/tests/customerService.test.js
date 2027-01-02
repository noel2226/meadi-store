import assert from "node:assert/strict";
import test from "node:test";
import {
  addCustomerAddress, createCustomer, deleteCustomerAddress, getCustomer,
  listCustomers, setCustomerStatus, updateCustomerAddress,
} from "../src/services/customerService.js";

test("customer listing uses credentialed search, status, and pagination", async (t) => {
  const calls = t.mock.method(globalThis, "fetch", async () => Response.json({ items: [], total: 0 }));
  await listCustomers({ search: "Selam", status: "active", page: 2 });
  const [url, options] = calls.mock.calls[0].arguments;
  const parsed = new URL(url);
  assert.equal(parsed.pathname, "/api/admin/customers");
  assert.equal(parsed.searchParams.get("search"), "Selam");
  assert.equal(parsed.searchParams.get("status"), "active");
  assert.equal(parsed.searchParams.get("page"), "2");
  assert.equal(options.credentials, "include");
  await getCustomer(9);
  assert.equal(new URL(calls.mock.calls[1].arguments[0]).pathname, "/api/admin/customers/9");
});

test("customer and address writes carry CSRF and do not retry", async (t) => {
  const previous = globalThis.document;
  globalThis.document = { cookie: "meadi_csrf=abc%2F123" };
  t.after(() => { globalThis.document = previous; });
  const calls = t.mock.method(globalThis, "fetch", async () => Response.json({ id: 9 }));
  await createCustomer({ first_name: "Selam", last_name: "T", email: "s@example.org" });
  await setCustomerStatus(9, "suspended");
  await addCustomerAddress(9, { city: "Kampala" });
  await updateCustomerAddress(9, 4, { is_default_shipping: true });
  for (const call of calls.mock.calls) {
    assert.equal(call.arguments[1].credentials, "include");
    assert.equal(call.arguments[1].headers["X-CSRF-Token"], "abc/123");
  }
  assert.equal(calls.mock.calls[1].arguments[1].method, "PATCH");
  assert.equal(new URL(calls.mock.calls[3].arguments[0]).pathname, "/api/admin/customers/9/addresses/4");
  calls.mock.mockImplementation(async () => new Response(null, { status: 204 }));
  assert.equal(await deleteCustomerAddress(9, 4), undefined);
});

test("validation errors are readable and failed writes are not retried", async (t) => {
  const previous = globalThis.document;
  globalThis.document = { cookie: "" };
  t.after(() => { globalThis.document = previous; });
  const calls = t.mock.method(globalThis, "fetch", async () =>
    Response.json({ detail: { json: { email: ["Invalid address"] } } }, { status: 422 }));
  await assert.rejects(createCustomer({}), (error) => {
    assert.equal(error.status, 422);
    assert.equal(error.fields.email, "Invalid address");
    return true;
  });
  assert.equal(calls.mock.callCount(), 1);
});
