import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import {
  CART_STORAGE_KEY, clearGuestCart, normalizeCart, readGuestCart, totalItems, writeGuestCart,
} from "../src/features/cart/cartStorage.js";
import {
  addCustomerCartItem, clearCustomerCart, getCustomerCart, mergeCustomerCart,
  removeCustomerCartItem, setCustomerCartCurrency, updateCustomerCartItem,
} from "../src/services/cartService.js";

function memoryStorage(value = null) {
  return {
    value,
    getItem() { return this.value; },
    setItem(_key, next) { this.value = next; },
    removeItem() { this.value = null; },
  };
}

test("enabled checkout has a pointer cursor and only the disabled button has unavailable styling", async () => {
  const css = await readFile(new URL("../src/features/cart/Cart.css", import.meta.url), "utf8");
  assert.match(css, /\.cart-summary \.cart-checkout\s*\{[^}]*cursor:\s*pointer;/s);
  assert.match(css, /\.cart-summary \.cart-checkout:disabled\s*\{[^}]*cursor:\s*not-allowed;/s);
});

test("guest cart storage is versioned, normalized, persistent, and recovers from invalid data", () => {
  const storage = memoryStorage("not-json");
  const recovered = readGuestCart(storage);
  assert.equal(recovered.version, 1);
  assert.equal(recovered.currency, "UGX");
  assert.deepEqual(recovered.items, []);
  assert.match(recovered.merge_id, /^[a-zA-Z0-9_-]{16,64}$/);
  const cart = writeGuestCart({ version: 1, currency: "USD", items: [
    { book_id: 8, quantity: 2 }, { book_id: 8, quantity: 3 }, { book_id: -1, quantity: 9 },
    { book_id: 4, quantity: 0 }, { book_id: 9, quantity: 1.5 },
  ] }, storage);
  assert.deepEqual(cart.items, [{ book_id: 8, quantity: 5 }]);
  assert.match(storage.value, /"version":1/);
  assert.equal(CART_STORAGE_KEY, "meadi-store-cart-v1");
  assert.deepEqual(readGuestCart(storage), cart);
  assert.equal(totalItems(cart.items), 5);
  clearGuestCart(storage);
  assert.equal(storage.value, null);
  assert.deepEqual(normalizeCart({ version: 0, items: [{ book_id: 1, quantity: 2 }] }).items, []);
});

test("customer cart endpoints include cookies, CSRF headers, and server-side operations", async (t) => {
  const previous = globalThis.document;
  globalThis.document = { cookie: "meadi_csrf=token%2Fvalue" };
  t.after(() => { globalThis.document = previous; });
  let result = { items: [], item_count: 0, currency: "UGX", subtotal: "0" };
  const calls = t.mock.method(globalThis, "fetch", async () => Response.json(result));
  await getCustomerCart();
  await addCustomerCartItem(7, 2);
  await updateCustomerCartItem(11, 3);
  await removeCustomerCartItem(11);
  await clearCustomerCart();
  await setCustomerCartCurrency("USD");
  await mergeCustomerCart([{ book_id: 7, quantity: 1 }], "USD", "guest-cart-identifier-123");
  assert.equal(calls.mock.callCount(), 7);
  for (const call of calls.mock.calls) {
    assert.equal(call.arguments[1].credentials, "include");
    if (call.arguments[1].method !== "GET") assert.equal(call.arguments[1].headers["X-CSRF-Token"], "token/value");
  }
  assert.equal(new URL(calls.mock.calls[0].arguments[0]).pathname, "/api/customer/cart");
  assert.deepEqual(JSON.parse(calls.mock.calls[1].arguments[1].body), { book_id: 7, quantity: 2 });
  assert.deepEqual(JSON.parse(calls.mock.calls[6].arguments[1].body), { items: [{ book_id: 7, quantity: 1 }], currency: "USD", merge_id: "guest-cart-identifier-123" });
});

test("cart service surfaces backend validation failures", async (t) => {
  const previous = globalThis.document;
  globalThis.document = { cookie: "" };
  t.after(() => { globalThis.document = previous; });
  t.mock.method(globalThis, "fetch", async () => Response.json({ detail: "Requested quantity exceeds available stock." }, { status: 409 }));
  await assert.rejects(addCustomerCartItem(2, 5), (error) => error.status === 409 && /stock/.test(error.message));
});
