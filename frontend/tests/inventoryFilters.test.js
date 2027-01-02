import assert from "node:assert/strict";
import test from "node:test";
import { filterInventory, inventorySummary, stockStatuses } from "../src/features/admin/inventoryView.js";

const rows = [
  { title_en: "Stories", title_ti: "ዛንታ", stock_quantity: 5, status: "low_stock" },
  { title_en: "Poems", title_ti: "ግጥሚ", stock_quantity: 0, status: "out_of_stock" },
  { title_en: "History", title_ti: "ታሪኽ", stock_quantity: 10, status: "in_stock" },
];

test("overview totals all books and units independently of filters", () => {
  assert.deepEqual(inventorySummary(rows), { books: 3, units: 15, low: 1, out: 1 });
  assert.deepEqual(inventorySummary([]), { books: 0, units: 0, low: 0, out: 0 });
});

test("title search includes Tigrinya and combines with status", () => {
  assert.deepEqual(filterInventory(rows, { search: " poEM " }), [rows[1]]);
  assert.deepEqual(filterInventory(rows, { search: "ዛንታ" }), [rows[0]]);
  assert.deepEqual(filterInventory(rows, { status: "out_of_stock" }), [rows[1]]);
  assert.deepEqual(filterInventory(rows, { search: "ታሪኽ", status: "low_stock" }), []);
  assert.equal(stockStatuses.low_stock, "Low stock");
});
