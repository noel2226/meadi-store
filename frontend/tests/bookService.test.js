import assert from "node:assert/strict";
import test from "node:test";
import { createBook, deleteBook, getAdminBooks, updateBook } from "../src/services/bookService.js";

const api = "http://localhost:8000";
const book = { id: 27, title_ti: "ግጥሚ", stock_quantity: 4, is_active: false };

function mockCookies(t, cookie = "preferences=en; meadi_csrf=a%2Fb") {
  const previous = Object.getOwnPropertyDescriptor(globalThis, "document");
  Object.defineProperty(globalThis, "document", { configurable: true, value: { cookie } });
  t.after(() => {
    if (previous) Object.defineProperty(globalThis, "document", previous);
    else delete globalThis.document;
  });
}

test("lists active and inactive inventory using the credentialed admin endpoint", async (t) => {
  t.mock.method(globalThis, "fetch", async (url, options) => {
    assert.equal(url, api + "/api/admin/books");
    assert.deepEqual(options, { method: "GET", credentials: "include" });
    return Response.json([book]);
  });
  assert.deepEqual(await getAdminBooks(), [book]);
});

test("creates a book with JSON, session cookies and the decoded CSRF token", async (t) => {
  mockCookies(t);
  const draft = { slug: "poems", title_en: "Poems", title_ti: book.title_ti };
  t.mock.method(globalThis, "fetch", async (url, options) => {
    assert.equal(url, api + "/api/books");
    assert.equal(options.method, "POST");
    assert.equal(options.credentials, "include");
    assert.deepEqual(options.headers, { "Content-Type": "application/json", "X-CSRF-Token": "a/b" });
    assert.deepEqual(JSON.parse(options.body), draft);
    return Response.json(book, { status: 201 });
  });
  assert.deepEqual(await createBook(draft), book);
});

test("patches by numeric ID, sending only the requested change including zero stock", async (t) => {
  mockCookies(t);
  t.mock.method(globalThis, "fetch", async (url, options) => {
    assert.equal(url, api + "/api/books/27");
    assert.equal(options.method, "PATCH");
    assert.equal(options.credentials, "include");
    assert.deepEqual(options.headers, { "Content-Type": "application/json", "X-CSRF-Token": "a/b" });
    assert.deepEqual(JSON.parse(options.body), { stock_quantity: 0 });
    return Response.json({ ...book, stock_quantity: 0 });
  });
  assert.deepEqual(await updateBook(book.id, { stock_quantity: 0 }), { ...book, stock_quantity: 0 });
});

test("deletes by numeric ID with CSRF and accepts the empty 204 response", async (t) => {
  mockCookies(t);
  t.mock.method(globalThis, "fetch", async (url, options) => {
    assert.equal(url, api + "/api/books/27");
    assert.deepEqual(options, {
      method: "DELETE", credentials: "include", headers: { "X-CSRF-Token": "a/b" },
    });
    return new Response(null, { status: 204 });
  });
  assert.equal(await deleteBook(book.id), undefined);
});

test("reports APIFlask validation details by field", async (t) => {
  mockCookies(t);
  const messages = { title_en: ["Field required"], price_usd: ["Too many decimal places"] };
  t.mock.method(globalThis, "fetch", async () => Response.json({ detail: { json: messages } }, { status: 422 }));
  await assert.rejects(createBook({}), (error) => {
    assert.equal(error.status, 422);
    assert.deepEqual(error.fields, { title_en: "Field required", price_usd: "Too many decimal places" });
    assert.match(error.message, /Too many decimal places/);
    return true;
  });
});

test("propagates duplicate-slug and authorization errors and never retries a write", async (t) => {
  mockCookies(t, "");
  const responses = [
    Response.json({ detail: "Book slug already exists" }, { status: 409 }),
    Response.json({ detail: "A valid CSRF token is required." }, { status: 403 }),
  ];
  const fetchMock = t.mock.method(globalThis, "fetch", async (_, options) => {
    assert.equal(options.headers["X-CSRF-Token"], undefined);
    return responses.shift();
  });
  await assert.rejects(createBook({ slug: "poems" }), /Book slug already exists/);
  await assert.rejects(deleteBook(book.id), /valid CSRF token/);
  assert.equal(fetchMock.mock.callCount(), 2);
});

test("reports server status for a non-JSON error and a readable offline error", async (t) => {
  const fetchMock = t.mock.method(globalThis, "fetch", async () => new Response("Unavailable", { status: 503 }));
  await assert.rejects(getAdminBooks(), /status 503/);
  fetchMock.mock.mockImplementation(async () => { throw new TypeError("offline"); });
  await assert.rejects(getAdminBooks(), /Cannot reach the Meadi Store server/);
});
