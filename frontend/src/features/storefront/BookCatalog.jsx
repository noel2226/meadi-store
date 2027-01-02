import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { BilingualCopy } from "./BilingualText.jsx";
import BookCard from "./BookCard.jsx";
import { categoriesFromBooks, filterPublicBooks, pageOf } from "./catalogData.js";
import { inlineText, text } from "./translations.js";
import usePublicBooks from "./usePublicBooks.js";

export default function BookCatalog({ initialBooks = null }) {
  const { books, loading, error, retry } = usePublicBooks(initialBooks);
  const [params, setParams] = useSearchParams();
  const search = params.get("search") || "";
  const category = params.get("category") || "";
  const format = params.get("format") || "";
  const sort = ["newest", "title", "price_asc", "price_desc"].includes(params.get("sort")) ? params.get("sort") : "newest";
  const [searchInput, setSearchInput] = useState(search);
  useEffect(() => { setSearchInput(search); }, [search]);
  const categories = categoriesFromBooks(books || []);
  const filtered = filterPublicBooks(books || [], { search, category, format, sort });
  const page = pageOf(filtered, params.get("page"));
  function setFilter(key, value) {
    const next = new URLSearchParams(params);
    if (value) next.set(key, value); else next.delete(key);
    if (key !== "page") next.delete("page");
    setParams(next);
  }
  return <section className="store-container store-catalog-page">
    <div className="store-page-intro"><BilingualCopy as="h1" section="catalog" id="title" variant="heading" /><BilingualCopy as="p" section="catalog" id="introduction" /></div>
    <div className="store-catalog-layout"><aside className="store-filters" aria-label={text("catalog", "filters")}>
      <form onSubmit={(event) => { event.preventDefault(); setFilter("search", searchInput.trim()); }}>
        <label htmlFor="catalog-search"><BilingualCopy section="catalog" id="search" /></label>
        <div className="store-filter-search"><input id="catalog-search" type="search" value={searchInput} maxLength="255" onChange={(event) => setSearchInput(event.target.value)} />
          <button type="submit"><BilingualCopy section="navigation" id="searchButton" /></button></div>
      </form>
      <label htmlFor="catalog-category"><BilingualCopy section="catalog" id="category" /></label>
      <select id="catalog-category" value={category} onChange={(event) => setFilter("category", event.target.value)}>
        <option value="">{inlineText("catalog", "allCategories")}</option>
        {categories.map((item) => <option key={item.name} value={item.name}>{item.name} ({item.count})</option>)}
      </select>
      <label htmlFor="catalog-format"><BilingualCopy section="catalog" id="format" /></label>
      <select id="catalog-format" value={format} onChange={(event) => setFilter("format", event.target.value)}>
        <option value="">{inlineText("catalog", "allFormats")}</option>
        <option value="physical">{inlineText("books", "physical")}</option>
        <option value="ebook">{inlineText("books", "ebook")}</option>
      </select>
      <button className="store-clear-button" type="button" onClick={() => { setSearchInput(""); setParams(new URLSearchParams()); }}><BilingualCopy section="catalog" id="clear" /></button>
    </aside>
      <div className="store-catalog-results"><div className="store-results-heading"><BilingualCopy as="p" section="catalog" id="results" params={{ count: filtered.length }} />
        <label htmlFor="catalog-sort"><BilingualCopy section="catalog" id="sort" /><select id="catalog-sort" value={sort} onChange={(event) => setFilter("sort", event.target.value)}>
          {["newest", "titleSort", "priceLow", "priceHigh"].map((id, index) => <option key={id} value={["newest", "title", "price_asc", "price_desc"][index]}>{inlineText("catalog", id)}</option>)}
        </select></label></div>
        {loading && <BilingualCopy as="p" role="status" className="store-message" section="catalog" id="loading" />}
        {error && <div role="alert" className="store-message"><BilingualCopy as="p" section="catalog" id="error" /><button type="button" onClick={retry}><BilingualCopy section="catalog" id="retry" /></button></div>}
        {!loading && !error && filtered.length === 0 && <BilingualCopy as="p" className="store-message" section="catalog" id="empty" />}
        {!loading && !error && page.items.length > 0 && <><div className="store-book-grid">{page.items.map((book) => <BookCard key={book.id} book={book} />)}</div>
          {page.totalPages > 1 && <div className="store-pagination"><button type="button" disabled={page.page <= 1} onClick={() => setFilter("page", String(page.page - 1))}><BilingualCopy section="catalog" id="previous" /></button>
            <BilingualCopy section="catalog" id="page" params={{ page: page.page, total: page.totalPages }} />
            <button type="button" disabled={page.page >= page.totalPages} onClick={() => setFilter("page", String(page.page + 1))}><BilingualCopy section="catalog" id="next" /></button></div>}
        </>}
      </div>
    </div>
  </section>;
}
