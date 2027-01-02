export const stockStatuses = {
  in_stock: "In stock",
  low_stock: "Low stock",
  out_of_stock: "Out of stock",
};

export function inventorySummary(rows) {
  return {
    books: rows.length,
    units: rows.reduce((total, row) => total + row.stock_quantity, 0),
    low: rows.filter((row) => row.status === "low_stock").length,
    out: rows.filter((row) => row.status === "out_of_stock").length,
  };
}

export function filterInventory(rows, { search = "", status = "" } = {}) {
  const term = search.trim().normalize().toLocaleLowerCase();
  return rows.filter((row) => {
    if (status && row.status !== status) return false;
    if (!term) return true;
    return [row.title_en, row.title_ti].some((title) =>
      title.normalize().toLocaleLowerCase().includes(term));
  });
}
