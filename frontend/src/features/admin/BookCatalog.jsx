import { useState } from "react";
import BookCover from "../../components/BookCover.jsx";
import { filterBooks, stockWarning } from "./catalogFilters.js";

const prices = new Intl.NumberFormat("en", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const dates = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "long" });

function formatLabel(format) {
  return format === "ebook" ? "Ebook" : "Physical";
}

function Stock({ quantity, threshold }) {
  const warning = stockWarning(quantity, threshold);
  return (
    <>
      {quantity}
      {warning && (
        <> <span className={quantity === 0 ? "book-stock-out" : "book-stock-low"}>{warning}</span></>
      )}
    </>
  );
}

export function BookCatalog({ books, onView, onEdit, onStock, onStatusChange, disabled }) {
  const [search, setSearch] = useState("");
  const [category, setCategory] = useState("");
  const [status, setStatus] = useState("");
  const categories = new Set(books.map((book) => book.category));
  // Keep the selected option available if its last book is removed.
  if (category) categories.add(category);
  const visible = filterBooks(books, { search, category, status });

  function clearFilters() {
    setSearch("");
    setCategory("");
    setStatus("");
  }

  return (
    <>
      <div className="book-filters">
        <label className="book-field">
          Search titles or authors
          <input type="search" value={search} onChange={(event) => setSearch(event.target.value)} />
        </label>
        <label className="book-field">
          Category
          <select value={category} onChange={(event) => setCategory(event.target.value)}>
            <option value="">All categories</option>
            {[...categories].sort((a, b) => a.localeCompare(b)).map((value) => (
              <option key={value} value={value}>{value}</option>
            ))}
          </select>
        </label>
        <label className="book-field">
          Status
          <select value={status} onChange={(event) => setStatus(event.target.value)}>
            <option value="">All statuses</option>
            <option value="active">Active</option>
            <option value="inactive">Inactive</option>
          </select>
        </label>
        {(search || category || status) && (
          <button type="button" className="book-button" onClick={clearFilters}>Clear filters</button>
        )}
      </div>
      {!visible.length ? (
        <p role="status">{books.length ? "No books match these filters." : "No books in the catalog yet."}</p>
      ) : (
        <div className="admin-books-scroll" role="region" aria-label="Book catalog" tabIndex={0}>
          <table className="admin-books-table" aria-label="Book catalog">
            <thead>
              <tr>
                <th scope="col">Title</th>
                <th scope="col">Author</th>
                <th scope="col">Format</th>
                <th scope="col" className="admin-books-number">Price (UGX)</th>
                <th scope="col" className="admin-books-number">Price (USD)</th>
                <th scope="col">Stock</th>
                <th scope="col">Status</th>
                <th scope="col">Actions</th>
              </tr>
            </thead>
            <tbody>
              {visible.map((book) => (
                <tr key={book.id}>
                  <th scope="row">
                    <BookCover book={book} className="book-cover-thumb" />
                    {book.title_en}
                    <span lang="ti" className="book-secondary-line">{book.title_ti}</span>
                  </th>
                  <td>
                    {book.author_en}
                    <span lang="ti" className="book-secondary-line">{book.author_ti}</span>
                  </td>
                  <td>{formatLabel(book.book_format)}</td>
                  <td className="admin-books-number">{prices.format(book.price_ugx)}</td>
                  <td className="admin-books-number">{prices.format(book.price_usd)}</td>
                  <td><Stock quantity={book.stock_quantity} threshold={book.low_stock_threshold} /></td>
                  <td>{book.is_active ? "Active" : "Inactive"}</td>
                  <td>
                    <div className="book-row-actions" role="group" aria-label={`Actions for ${book.title_en}`}>
                      <button type="button" className="book-button" disabled={disabled} onClick={() => onView(book)}>View</button>
                      <button type="button" className="book-button" disabled={disabled} onClick={() => onEdit(book)}>Edit</button>
                      <button type="button" className="book-button" disabled={disabled} onClick={() => onStock(book)}>Stock</button>
                      <button type="button" className="book-button" disabled={disabled} onClick={() => onStatusChange(book)}>
                        {book.is_active ? "Deactivate" : "Activate"}
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}

export function BookDetails({ book, onBack, onEdit }) {
  return (
    <section className="book-details book-panel" aria-label={`Details for ${book.title_en}`}>
      <h3>{book.title_en}<span className="book-secondary-line" lang="ti">{book.title_ti}</span></h3>
      <BookCover book={book} className="book-cover-preview" />
      <dl className="book-detail-grid">
        <div><dt>English author</dt><dd>{book.author_en}</dd></div>
        <div><dt>Tigrinya author</dt><dd lang="ti">{book.author_ti}</dd></div>
        <div><dt>English description</dt><dd className="book-description">{book.description_en}</dd></div>
        <div><dt>Tigrinya description</dt><dd className="book-description" lang="ti">{book.description_ti}</dd></div>
        <div><dt>Category</dt><dd>{book.category}</dd></div>
        <div><dt>Format</dt><dd>{formatLabel(book.book_format)}</dd></div>
        <div><dt>Price (UGX)</dt><dd>{prices.format(book.price_ugx)}</dd></div>
        <div><dt>Price (USD)</dt><dd>{prices.format(book.price_usd)}</dd></div>
        <div><dt>Stock quantity</dt><dd><Stock quantity={book.stock_quantity} threshold={book.low_stock_threshold} /></dd></div>
        <div><dt>Low stock threshold</dt><dd>{book.low_stock_threshold ?? 5}</dd></div>
        <div><dt>Status</dt><dd>{book.is_active ? "Active" : "Inactive"}</dd></div>
        <div><dt>Pages</dt><dd>{book.pages ?? "Unspecified"}</dd></div>
        <div><dt>Cover image URL</dt><dd>{book.cover_image_url || "Unspecified"}</dd></div>
        <div><dt>Book ID</dt><dd>{book.id}</dd></div>
        <div><dt>Slug</dt><dd>{book.slug}</dd></div>
        <div><dt>Created</dt><dd><time dateTime={book.created_at}>{dates.format(new Date(book.created_at))}</time></dd></div>
      </dl>
      <div className="book-actions">
        <button type="button" className="book-button" onClick={onBack}>Back to books</button>
        <button type="button" className="book-button book-primary" onClick={() => onEdit(book)}>Edit book</button>
      </div>
    </section>
  );
}
