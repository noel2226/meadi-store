import { useCallback, useEffect, useRef, useState } from "react";
import BookCover from "../../components/BookCover";
import {
  adjustInventory, getInventory, getInventoryMovements, updateLowStockThreshold,
} from "../../services/inventoryService";
import { filterInventory, inventorySummary, stockStatuses } from "./inventoryView.js";
import "./Inventory.css";

const HISTORY_PAGE_SIZE = 20;
const MAX_QUANTITY = 2147483647;
const headings = {
  list: "Inventory",
  adjust: "Record stock change",
  threshold: "Low stock threshold",
  history: "Stock movement history",
};

function formatDate(value) {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "—" : date.toLocaleString();
}

function BookName({ book }) {
  return <><strong>{book.title_en}</strong><span className="inventory-secondary" lang="ti">{book.title_ti}</span></>;
}

function StatusBadge({ status }) {
  return <span className={`inventory-status inventory-status-${status}`}>
    {stockStatuses[status] ?? status}
  </span>;
}

function InventoryList({ rows, disabled, onAdjust, onThreshold, onHistory }) {
  if (!rows.length) return <p className="inventory-panel">No books match these filters.</p>;
  return (
    <div className="admin-books-scroll">
      <table className="admin-books-table inventory-table">
        <thead><tr>
          <th scope="col">Book</th>
          <th scope="col">Author</th>
          <th scope="col" className="admin-books-number">Stock</th>
          <th scope="col" className="admin-books-number">Low threshold</th>
          <th scope="col">Status</th>
          <th scope="col">Last stock update</th>
          <th scope="col">Actions</th>
        </tr></thead>
        <tbody>{rows.map((row) => (
          <tr key={row.book_id}>
            <td><div className="inventory-book">
              <BookCover book={row} className="inventory-cover" />
              <div><BookName book={row} /><span className="inventory-secondary">{row.slug}</span></div>
            </div></td>
            <td>{row.author_en}<span className="inventory-secondary" lang="ti">{row.author_ti}</span></td>
            <td className="admin-books-number">{row.stock_quantity.toLocaleString()}</td>
            <td className="admin-books-number">{row.low_stock_threshold.toLocaleString()}</td>
            <td><StatusBadge status={row.status} /></td>
            <td>{formatDate(row.last_updated)}</td>
            <td><div className="inventory-row-actions">
              <button type="button" disabled={disabled} onClick={() => onAdjust(row, "increase")}>Increase</button>
              <button type="button" disabled={disabled} onClick={() => onAdjust(row, "decrease")}>Decrease</button>
              <button type="button" disabled={disabled} onClick={() => onAdjust(row, "set")}>Set</button>
              <button type="button" disabled={disabled} onClick={() => onThreshold(row)}>Threshold</button>
              <button type="button" disabled={disabled} onClick={() => onHistory(row.book_id)}>History</button>
            </div></td>
          </tr>
        ))}</tbody>
      </table>
    </div>
  );
}

function MovementHistory({ books, selectedBookId, setSelectedBookId }) {
  const [offset, setOffset] = useState(0);
  const [page, setPage] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError("");
    setPage(null);
    getInventoryMovements({
      bookId: selectedBookId || undefined, offset, limit: HISTORY_PAGE_SIZE,
    }).then((result) => {
      if (!cancelled) setPage(result);
    }).catch((failure) => {
      if (!cancelled) setError(failure.message || "Could not load stock history.");
    }).finally(() => {
      if (!cancelled) setLoading(false);
    });
    return () => { cancelled = true; };
  }, [selectedBookId, offset, retry]);

  function changeBook(event) {
    setSelectedBookId(event.target.value ? Number(event.target.value) : "");
    setOffset(0);
  }

  return <div className="inventory-history">
    <label className="inventory-field">Book
      <select value={selectedBookId} onChange={changeBook}>
        <option value="">All books</option>
        {books.map((book) => <option key={book.book_id} value={book.book_id}>{book.title_en}</option>)}
      </select>
    </label>
    {loading && <p role="status">Loading stock history…</p>}
    {error && <p className="inventory-error" role="alert">
      {error} <button type="button" onClick={() => setRetry((value) => value + 1)}>Retry</button>
    </p>}
    {page && (page.items.length ? <>
      <div className="admin-books-scroll">
        <table className="admin-books-table inventory-movements">
          <thead><tr>
            <th scope="col">When</th><th scope="col">Book</th><th scope="col">Action</th>
            <th scope="col" className="admin-books-number">Before</th>
            <th scope="col" className="admin-books-number">Change</th>
            <th scope="col" className="admin-books-number">After</th>
            <th scope="col">Reason and notes</th><th scope="col">Administrator</th>
          </tr></thead>
          <tbody>{page.items.map((movement) => <tr key={movement.id}>
            <td>{formatDate(movement.created_at)}</td>
            <td>{movement.book_title_en}<span className="inventory-secondary" lang="ti">{movement.book_title_ti}</span></td>
            <td>{movement.movement_type}</td>
            <td className="admin-books-number">{movement.previous_quantity.toLocaleString()}</td>
            <td className="admin-books-number">{movement.change_quantity > 0 ? "+" : ""}{movement.change_quantity.toLocaleString()}</td>
            <td className="admin-books-number">{movement.new_quantity.toLocaleString()}</td>
            <td>{movement.reason}{movement.notes && <span className="inventory-secondary">{movement.notes}</span>}</td>
            <td>{movement.administrator || "—"}</td>
          </tr>)}</tbody>
        </table>
      </div>
      <div className="inventory-pagination">
        <span>{offset + 1}–{offset + page.items.length} of {page.total} movements</span>
        <button type="button" disabled={offset === 0} onClick={() => setOffset((value) => Math.max(0, value - HISTORY_PAGE_SIZE))}>Previous</button>
        <button type="button" disabled={offset + page.items.length >= page.total} onClick={() => setOffset((value) => value + HISTORY_PAGE_SIZE)}>Next</button>
      </div>
    </> : <p className="inventory-panel">No stock movements found for this selection.</p>)}
  </div>;
}

export default function Inventory() {
  const [books, setBooks] = useState(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("");
  const [view, setView] = useState("list");
  const [selectedBookId, setSelectedBookId] = useState("");
  const [adjustment, setAdjustment] = useState({ action: "increase", quantity: "", reason: "", notes: "" });
  const [threshold, setThreshold] = useState("");
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState("");
  const [notice, setNotice] = useState("");
  const mounted = useRef(false);
  const requestNumber = useRef(0);
  const submitting = useRef(false);
  const heading = useRef(null);

  const refresh = useCallback(async () => {
    const request = ++requestNumber.current;
    setLoading(true);
    setLoadError("");
    try {
      const data = await getInventory();
      if (mounted.current && request === requestNumber.current) setBooks(data);
    } catch (error) {
      if (mounted.current && request === requestNumber.current) setLoadError(error.message || "Could not load inventory.");
    } finally {
      if (mounted.current && request === requestNumber.current) setLoading(false);
    }
  }, []);

  useEffect(() => {
    mounted.current = true;
    void refresh();
    return () => {
      mounted.current = false;
      requestNumber.current++;
    };
  }, [refresh]);

  function openView(nextView, row = null, action = "increase") {
    setActionError("");
    setNotice("");
    setSelectedBookId(row?.book_id ?? (nextView === "history" ? "" : books?.[0]?.book_id ?? ""));
    setAdjustment({ action, quantity: "", reason: "", notes: "" });
    setThreshold(row ? String(row.low_stock_threshold) : String(books?.[0]?.low_stock_threshold ?? 0));
    setView(nextView);
    requestAnimationFrame(() => heading.current?.focus());
  }

  const selectedBook = books?.find((book) => book.book_id === Number(selectedBookId));

  function selectBook(event) {
    const bookId = Number(event.target.value);
    setSelectedBookId(bookId);
    if (view === "threshold") {
      setThreshold(String(books.find((book) => book.book_id === bookId)?.low_stock_threshold ?? 0));
    }
  }

  async function submitAdjustment(event) {
    event.preventDefault();
    if (submitting.current) return;
    const quantity = Number(adjustment.quantity);
    const reason = adjustment.reason.trim();
    const notes = adjustment.notes.trim();
    if (!selectedBook) { setActionError("Choose a book."); return; }
    if (!Number.isInteger(quantity) || quantity < (adjustment.action === "set" ? 0 : 1) || quantity > MAX_QUANTITY) {
      setActionError("Enter a valid whole-number quantity."); return;
    }
    if (adjustment.action === "decrease" && quantity > selectedBook.stock_quantity) {
      setActionError("The decrease cannot exceed the current stock."); return;
    }
    if (!reason || reason.length > 100 || notes.length > 2000) {
      setActionError("Provide a reason of up to 100 characters and notes of up to 2,000 characters."); return;
    }
    submitting.current = true;
    setBusy(true);
    setActionError("");
    try {
      const saved = await adjustInventory(selectedBook.book_id, {
        action: adjustment.action, quantity, reason, notes: notes || null,
      });
      if (!mounted.current) return;
      setBooks((current) => current.map((book) => book.book_id === saved.book_id ? saved : book));
      setView("list");
      setNotice(`Stock for ${saved.title_en} is now ${saved.stock_quantity}.`);
      void refresh();
    } catch (error) {
      if (mounted.current) setActionError(error.message || "Could not update stock.");
    } finally {
      submitting.current = false;
      if (mounted.current) setBusy(false);
    }
  }

  async function submitThreshold(event) {
    event.preventDefault();
    if (submitting.current) return;
    const value = Number(threshold);
    if (!selectedBook) { setActionError("Choose a book."); return; }
    if (!Number.isInteger(value) || value < 0 || value > MAX_QUANTITY) {
      setActionError("Enter a threshold between 0 and 2,147,483,647."); return;
    }
    submitting.current = true;
    setBusy(true);
    setActionError("");
    try {
      const saved = await updateLowStockThreshold(selectedBook.book_id, value);
      if (!mounted.current) return;
      setBooks((current) => current.map((book) => book.book_id === saved.book_id ? saved : book));
      setView("list");
      setNotice(`Low stock threshold for ${saved.title_en} is now ${saved.low_stock_threshold}.`);
      void refresh();
    } catch (error) {
      if (mounted.current) setActionError(error.message || "Could not update the threshold.");
    } finally {
      submitting.current = false;
      if (mounted.current) setBusy(false);
    }
  }

  const allBooks = books ?? [];
  const summary = inventorySummary(allBooks);
  const displayed = filterInventory(allBooks, { search, status });

  return <section className="inventory-management" aria-labelledby="inventory-heading">
    <div className="inventory-heading">
      <div><h2 id="inventory-heading" ref={heading} tabIndex={-1}>{headings[view]}</h2>
        <p>Track stock levels and keep a record of every adjustment.</p></div>
      {view === "list" ? <div className="inventory-heading-actions">
        <button type="button" disabled={!books?.length || loading} onClick={() => openView("adjust")}>Record stock change</button>
        <button type="button" disabled={!books || loading} onClick={() => openView("history")}>View history</button>
      </div> : <button type="button" disabled={busy} onClick={() => openView("list")}>Back to inventory</button>}
    </div>

    {notice && <p className="inventory-success" role="status">{notice}</p>}
    {view === "list" && <>
      <div className="inventory-overview">
        <div className="inventory-metric"><span>Books tracked</span><strong>{summary.books.toLocaleString()}</strong></div>
        <div className="inventory-metric"><span>Units in stock</span><strong>{summary.units.toLocaleString()}</strong></div>
        <div className="inventory-metric inventory-metric-low"><span>Low stock</span><strong>{summary.low.toLocaleString()}</strong></div>
        <div className="inventory-metric inventory-metric-out"><span>Out of stock</span><strong>{summary.out.toLocaleString()}</strong></div>
      </div>
      <div className="inventory-filters">
        <label className="inventory-field">Search titles
          <input type="search" value={search} maxLength={255} placeholder="English or Tigrinya title"
            onChange={(event) => setSearch(event.target.value)} />
        </label>
        <label className="inventory-field">Stock status
          <select value={status} onChange={(event) => setStatus(event.target.value)}>
            <option value="">All statuses</option>
            {Object.entries(stockStatuses).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
          </select>
        </label>
      </div>
      {loading && <p role="status">{books ? "Refreshing inventory…" : "Loading inventory…"}</p>}
      {loadError && <p className="inventory-error" role="alert">
        {loadError} <button type="button" onClick={refresh}>Retry</button>
      </p>}
      {books && !loading && (books.length
        ? <InventoryList rows={displayed} disabled={busy} onAdjust={(row, action) => openView("adjust", row, action)}
            onThreshold={(row) => openView("threshold", row)} onHistory={(bookId) => openView("history", { book_id: bookId })} />
        : <p className="inventory-panel">No books are in the inventory yet. Add books from the Books page.</p>)}
    </>}

    {(view === "adjust" || view === "threshold") && <form className="inventory-panel inventory-form"
      onSubmit={view === "adjust" ? submitAdjustment : submitThreshold}>
      <label className="inventory-field">Book
        <select value={selectedBookId} onChange={selectBook} disabled={busy} required>
          {allBooks.map((book) => <option key={book.book_id} value={book.book_id}>{book.title_en}</option>)}
        </select>
      </label>
      {selectedBook && <p className="inventory-current">
        <BookName book={selectedBook} /> Current stock: <strong>{selectedBook.stock_quantity.toLocaleString()}</strong>
        {" · "}Low threshold: <strong>{selectedBook.low_stock_threshold.toLocaleString()}</strong>
      </p>}
      {view === "adjust" ? <>
        <label className="inventory-field">Action
          <select value={adjustment.action} disabled={busy} onChange={(event) => setAdjustment((current) => ({ ...current, action: event.target.value, quantity: "" }))}>
            <option value="increase">Increase stock</option><option value="decrease">Decrease stock</option><option value="set">Set exact stock</option>
          </select>
        </label>
        <label className="inventory-field">{adjustment.action === "set" ? "New stock quantity" : "Quantity to change"}
          <input type="number" min={adjustment.action === "set" ? "0" : "1"} max={MAX_QUANTITY} step="1" required
            value={adjustment.quantity} disabled={busy} onChange={(event) => setAdjustment((current) => ({ ...current, quantity: event.target.value }))} />
        </label>
        <label className="inventory-field">Reason
          <input type="text" maxLength={100} required value={adjustment.reason} disabled={busy}
            placeholder="For example, new delivery or damaged stock"
            onChange={(event) => setAdjustment((current) => ({ ...current, reason: event.target.value }))} />
        </label>
        <label className="inventory-field">Notes (optional)
          <textarea maxLength={2000} value={adjustment.notes} disabled={busy}
            onChange={(event) => setAdjustment((current) => ({ ...current, notes: event.target.value }))} />
        </label>
      </> : <label className="inventory-field">Alert when stock is at or below
        <input type="number" min="0" max={MAX_QUANTITY} step="1" required value={threshold} disabled={busy}
          onChange={(event) => setThreshold(event.target.value)} />
      </label>}
      {actionError && <p className="inventory-error" role="alert">{actionError}</p>}
      <div className="inventory-form-actions">
        <button type="button" disabled={busy} onClick={() => openView("list")}>Cancel</button>
        <button type="submit" className="inventory-primary" disabled={busy}>
          {busy ? "Saving…" : view === "adjust" ? "Save stock change" : "Save threshold"}
        </button>
      </div>
    </form>}

    {view === "history" && <MovementHistory books={allBooks} selectedBookId={selectedBookId}
      setSelectedBookId={setSelectedBookId} />}
  </section>;
}
