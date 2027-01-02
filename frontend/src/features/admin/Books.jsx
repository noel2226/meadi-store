import { useCallback, useEffect, useRef, useState } from "react";
import { createBook, getAdminBooks, updateBook } from "../../services/bookService";
import { BookCatalog, BookDetails } from "./BookCatalog.jsx";
import BookForm from "./BookForm.jsx";
import "./Books.css";

const headings = {
  list: "Books",
  create: "Add book",
  details: "Book details",
  edit: "Edit book",
  stock: "Update stock",
  status: "Change book status",
};

export default function Books() {
  const [books, setBooks] = useState(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [view, setView] = useState({ name: "list" });
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState("");
  const [notice, setNotice] = useState("");
  const mounted = useRef(false);
  const loadNumber = useRef(0);
  const submitting = useRef(false);
  const heading = useRef(null);
  const focusHeading = useRef(false);

  const refresh = useCallback(async () => {
    const request = ++loadNumber.current;
    setLoading(true);
    setLoadError("");
    try {
      const records = await getAdminBooks();
      if (request === loadNumber.current) setBooks(records);
    } catch (error) {
      if (request === loadNumber.current) setLoadError(error.message || "Could not load books.");
    } finally {
      if (request === loadNumber.current) setLoading(false);
    }
  }, []);

  useEffect(() => {
    mounted.current = true;
    void refresh();
    return () => {
      mounted.current = false;
      loadNumber.current++;
    };
  }, [refresh]);

  useEffect(() => {
    if (focusHeading.current) heading.current?.focus();
  }, [view]);

  function navigate(name, book = null) {
    focusHeading.current = true;
    setActionError("");
    setNotice("");
    setView({ name, book });
  }

  async function save(operation, message) {
    if (submitting.current) return;
    submitting.current = true;
    setBusy(true);
    setActionError("");
    setNotice("");
    try {
      const saved = await operation();
      if (!mounted.current) return;

      // Keep the confirmed change visible even if the subsequent list request fails.
      setBooks((current) => {
        if (view.name === "create") return [...current, saved];
        return current.map((book) => book.id === saved.id ? saved : book);
      });
      navigate("list");
      setNotice(message);
      void refresh();
    } finally {
      submitting.current = false;
      if (mounted.current) setBusy(false);
    }
  }

  function saveForm(payload) {
    if (view.name === "create") {
      return save(() => createBook(payload), "Book added.");
    }
    return save(() => updateBook(view.book.id, payload), "Book updated.");
  }

  async function confirmAction(event) {
    event.preventDefault();
    const book = view.book;
    try {
      if (view.name === "status") {
        await save(
          () => updateBook(book.id, { is_active: !book.is_active }),
          book.is_active ? "Book deactivated. Inventory history is preserved." : "Book activated.",
        );
      } else {
        const quantity = event.currentTarget.elements.stock_quantity.valueAsNumber;
        if (!Number.isInteger(quantity) || quantity < 0 || quantity > 2147483647) {
          setActionError("Enter a stock quantity between 0 and 2,147,483,647.");
          return;
        }
        await save(() => updateBook(book.id, { stock_quantity: quantity }), "Stock updated.");
      }
    } catch (error) {
      if (mounted.current) setActionError(error.fields?.stock_quantity || error.message);
    }
  }

  const book = view.book;
  return (
    <section className="book-management" aria-labelledby="books-heading">
      <div className="book-heading">
        <h2 id="books-heading" className="admin-section-title" ref={heading} tabIndex={-1}>
          {headings[view.name]}
        </h2>
        {view.name === "list" && (
          <button className="book-button book-primary" disabled={!books || loading}
            onClick={() => navigate("create")}>Add book</button>
        )}
      </div>

      {notice && <p className="book-success" role="status">{notice}</p>}
      <div hidden={view.name !== "list"}>
        {loading && <p role="status">{books ? "Refreshing books…" : "Loading books…"}</p>}
        {loadError && (
          <div className="book-error" role="alert">
            {loadError} <button className="book-button" onClick={refresh}>Retry loading</button>
          </div>
        )}
        {books && (
          <BookCatalog books={books} disabled={busy || loading}
            onView={(item) => navigate("details", item)}
            onEdit={(item) => navigate("edit", item)}
            onStock={(item) => navigate("stock", item)}
            onStatusChange={(item) => navigate("status", item)} />
        )}
      </div>

      {view.name === "details" && (
        <BookDetails book={book} onBack={() => navigate("list")} onEdit={() => navigate("edit", book)} />
      )}
      {(view.name === "create" || view.name === "edit") && (
        <BookForm key={book?.id ?? "new"} book={book} busy={busy}
          onSave={saveForm} onCancel={() => navigate("list")} />
      )}
      {(view.name === "stock" || view.name === "status") && (
        <form className="book-panel book-operation" onSubmit={confirmAction}>
          <h3>{book.title_en} <span lang="ti">{book.title_ti}</span></h3>
          {view.name === "stock" ? (
            <label className="book-field">Stock quantity
              <input name="stock_quantity" type="number" min="0" max="2147483647" step="1"
                required defaultValue={book.stock_quantity} disabled={busy} />
            </label>
          ) : (
            <p>{book.is_active
              ? "Deactivate this book to hide it from the storefront. Its inventory history will be preserved."
              : "Activate this book to make it available in the storefront again."}</p>
          )}
          {actionError && <p className="book-error" role="alert">{actionError}</p>}
          <div className="book-actions">
            <button type="button" className="book-button" disabled={busy}
              onClick={() => navigate("list")}>Cancel</button>
            <button type="submit" disabled={busy}
              className={view.name === "status" && book.is_active ? "book-button book-danger" : "book-button book-primary"}>
              {view.name === "status" ? (book.is_active ? "Deactivate book" : "Activate book") : "Save stock"}
            </button>
          </div>
        </form>
      )}
    </section>
  );
}
