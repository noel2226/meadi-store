export function categoriesFromBooks(books) {
  const counts = new Map();
  for (const book of books) {
    if (!book.is_active || !book.category) continue;
    counts.set(book.category, (counts.get(book.category) || 0) + 1);
  }
  return [...counts].map(([name, count]) => ({ name, count }))
    .sort((a, b) => a.name.localeCompare(b.name));
}

export function filterPublicBooks(books, { search = "", category = "", format = "", sort = "newest" } = {}) {
  const query = search.trim().toLocaleLowerCase();
  const matches = books.filter((book) => book.is_active &&
    (!category || book.category === category) &&
    (!format || book.book_format === format) &&
    (!query || [book.title_ti, book.title_en, book.author_ti, book.author_en]
      .some((value) => value?.toLocaleLowerCase().includes(query))));
  return matches.sort((a, b) => {
    if (sort === "title") return (a.title_ti || a.title_en).localeCompare(b.title_ti || b.title_en, "ti") || a.id - b.id;
    if (sort === "price_asc") return Number(a.price_ugx) - Number(b.price_ugx) || a.id - b.id;
    if (sort === "price_desc") return Number(b.price_ugx) - Number(a.price_ugx) || a.id - b.id;
    return b.id - a.id;
  });
}

export function pageOf(books, page, perPage = 12) {
  const totalPages = Math.max(1, Math.ceil(books.length / perPage));
  const current = Number.isInteger(Number(page)) ? Math.min(Math.max(Number(page), 1), totalPages) : 1;
  return { items: books.slice((current - 1) * perPage, current * perPage), page: current, totalPages, total: books.length };
}
