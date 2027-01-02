import assert from "node:assert/strict";
import test from "node:test";
import { filterBooks, stockWarning } from "../src/features/admin/catalogFilters.js";

const books = [
  {
    id: 8, title_en: "Stories from Home", title_ti: "ዛንታታት ካብ ገዛ",
    author_en: "Selam Tesfay", author_ti: "ሰላም ተስፋይ", category: "Fiction", is_active: true,
  },
  {
    id: 14, title_en: "The Moon", title_ti: "ወርሒ",
    author_en: "Ada Tesfay", author_ti: "ኣዳ ተስፋይ", category: "Fiction", is_active: false,
  },
  {
    id: 17, title_en: "100% Moonlight", title_ti: "ብርሃን ወርሒ",
    author_en: "Selam", author_ti: "ሰላም", category: "Poetry", is_active: false,
  },
];

test("the full catalog includes active and inactive books in the original order", () => {
  assert.deepEqual(filterBooks(books).map((book) => book.id), [8, 14, 17]);
  assert.deepEqual(filterBooks([]), []);
});

test("search matches substrings of English and Tigrinya titles and authors", () => {
  assert.deepEqual(filterBooks(books, { search: "  fRoM HOME " }), [books[0]]);
  assert.deepEqual(filterBooks(books, { search: "TESFAY" }), [books[0], books[1]]);
  assert.deepEqual(filterBooks(books, { search: "ወርሒ" }), [books[1], books[2]]);
  assert.deepEqual(filterBooks(books, { search: "ሰላም" }), [books[0], books[2]]);
  assert.deepEqual(filterBooks(books, { search: "%" }), [books[2]]);
});

test("category and active status compose with the current search", () => {
  assert.deepEqual(filterBooks(books, { status: "active" }), [books[0]]);
  assert.deepEqual(filterBooks(books, { status: "inactive" }), [books[1], books[2]]);
  assert.deepEqual(filterBooks(books, { search: "moon", category: "Fiction", status: "inactive" }), [books[1]]);
  assert.deepEqual(filterBooks(books, { search: "moon", category: "Fiction", status: "active" }), []);
  assert.deepEqual(filterBooks(books, { category: "Fic" }), []);
  assert.deepEqual(filterBooks(books, { category: "Removed category" }), []);
});

test("stock labels distinguish out of stock, low stock, and normal stock", () => {
  assert.equal(stockWarning(0), "Out of stock");
  assert.equal(stockWarning(1), "Low stock");
  assert.equal(stockWarning(5), "Low stock");
  assert.equal(stockWarning(6), "");
  assert.equal(stockWarning(6, 8), "Low stock");
  assert.equal(stockWarning(6, 2), "");
});
