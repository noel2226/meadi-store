const searchableFields = ["title_en", "title_ti", "author_en", "author_ti"];

export function filterBooks(books, { search = "", category = "", status = "" } = {}) {
  const query = search.trim().normalize().toLowerCase();
  return books.filter((book) => {
    if (category && book.category !== category) return false;
    if (status && book.is_active !== (status === "active")) return false;
    return !query || searchableFields.some((field) =>
      book[field].normalize().toLowerCase().includes(query)
    );
  });
}

export function stockWarning(quantity, threshold = 5) {
  if (quantity === 0) return "Out of stock";
  if (quantity <= threshold) return "Low stock";
  return "";
}
