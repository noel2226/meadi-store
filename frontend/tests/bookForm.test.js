import assert from "node:assert/strict";
import test from "node:test";
import { initialBookValues, prepareBookPayload } from "../src/features/admin/bookFormData.js";

const book = {
  id: 17, created_at: "2026-12-20T09:30:00Z", slug: "መጽሓፍ-1",
  title_en: "A book", title_ti: "መጽሓፍ", author_en: "Selam", author_ti: "ሰላም",
  description_en: "Short stories", description_ti: "ሓጸርቲ ዛንታታት",
  category: "Stories", book_format: "ebook", pages: 96, cover_image_url: "https://example.org/cover.jpg",
  price_ugx: "36000.00", price_usd: "10.00", stock_quantity: 3, is_active: false,
};

test("create preserves bilingual text and decimal strings and sets only writable fields", () => {
  const { id, created_at, ...expected } = book;
  const { payload, errors } = prepareBookPayload({ ...initialBookValues(book), id, created_at });
  assert.deepEqual(errors, {});
  assert.deepEqual(payload, expected);
});

test("new book defaults allow zero stock, null pages and no cover", () => {
  const defaults = initialBookValues();
  assert.equal(defaults.stock_quantity, "0");
  assert.equal(defaults.is_active, true);
  assert.equal(defaults.book_format, "physical");
  const result = prepareBookPayload({
    ...initialBookValues(book), pages: "", cover_image_url: "", stock_quantity: "0",
  });
  assert.deepEqual(result.errors, {});
  assert.equal(result.payload.pages, null);
  assert.equal(result.payload.cover_image_url, null);
  assert.equal(result.payload.stock_quantity, 0);
});

test("create reports per-field errors for text limits, invalid format and numeric bounds", () => {
  const invalid = {
    slug: "book with space", title_ti: "ሀ".repeat(256), author_en: "", category: "x".repeat(101),
    description_ti: "ሀ".repeat(21846), description_en: "", book_format: "audio",
    pages: "0", stock_quantity: "1.5", price_ugx: "10000000000.00", price_usd: "2.345",
    cover_image_url: "a".repeat(2049),
  };
  const { errors } = prepareBookPayload({ ...initialBookValues(book), ...invalid });
  assert.deepEqual(Object.keys(errors).sort(), Object.keys(invalid).sort());
});

test("create accepts the catalog's UTF-8, decimal precision and integer boundaries", () => {
  const values = { ...initialBookValues(book), description_ti: "ሀ".repeat(21845),
    stock_quantity: "0", pages: "2147483647", price_ugx: "9999999999.99", price_usd: "0.05" };
  assert.deepEqual(prepareBookPayload(values).errors, {});
  const { errors } = prepareBookPayload({ ...values, pages: "2147483648", stock_quantity: "-1",
    price_usd: "-0.01" });
  assert.deepEqual(Object.keys(errors).sort(), ["pages", "price_usd", "stock_quantity"]);
});

test("stock-only edit excludes unchanged values and server-managed fields", () => {
  const { payload, errors } = prepareBookPayload({
    ...initialBookValues(book), stock_quantity: "9", id: 25, created_at: "now",
  }, book);
  assert.deepEqual(errors, {});
  assert.deepEqual(payload, { stock_quantity: 9 });
});

test("PATCH accepts each editable field and keeps unchanged fields out", () => {
  const updates = { slug: "ሓድሽ-2", category: "History", book_format: "physical",
    pages: "125", cover_image_url: "https://example.org/new.jpg",
    title_en: "New", title_ti: "ሓድሽ", author_en: "Writer", author_ti: "ደራሲ",
    description_en: "Another description", description_ti: "ሓድሽ መግለጺ", price_ugx: "1234.50",
    price_usd: "1.50", stock_quantity: "0", is_active: true };
  for (const [key, value] of Object.entries(updates)) {
    const { payload, errors } = prepareBookPayload({ ...initialBookValues(book), [key]: value }, book);
    assert.deepEqual(errors, {});
    assert.deepEqual(payload, { [key]: ["pages", "stock_quantity"].includes(key) ? Number(value) : value });
  }
});

test("PATCH clears optional catalog fields only when their values change", () => {
  const cleared = { ...initialBookValues(book), pages: "", cover_image_url: "" };
  assert.deepEqual(prepareBookPayload(cleared, book), { payload: { pages: null, cover_image_url: null }, errors: {} });
  const empty = { ...book, pages: null, cover_image_url: null };
  assert.deepEqual(prepareBookPayload({ ...initialBookValues(empty), pages: " ", cover_image_url: " " }, empty),
    { payload: {}, errors: {} });
});

test("PATCH validates edited catalog fields before submission", () => {
  const invalid = { slug: "two/parts", category: "", book_format: "audio",
    pages: "0", cover_image_url: "x".repeat(2049) };
  const { payload, errors } = prepareBookPayload({ ...initialBookValues(book), ...invalid }, book);
  assert.deepEqual(Object.keys(errors).sort(), Object.keys(invalid).sort());
  assert.deepEqual(payload, {});
});

test("unchanged values and equivalent money formats produce an empty patch", () => {
  const values = { ...initialBookValues(book), price_usd: "10", price_ugx: "36000.0", pages: "096" };
  assert.deepEqual(prepareBookPayload(values, book), { payload: {}, errors: {} });
});
