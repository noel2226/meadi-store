import { useEffect, useState } from "react";
import BookCover from "../../components/BookCover.jsx";
import { getPublicBooks } from "../../services/bookService.js";

export default function Storefront() {
  const [books, setBooks] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    getPublicBooks().then(
      (records) => { if (active) setBooks(records); },
      (reason) => { if (active) setError(reason.message); },
    );
    return () => { active = false; };
  }, []);

  return (
    <main className="store-catalog">
      <h1>Meadi Store</h1>
      <h2>Books</h2>
      {error && <p role="alert">{error}</p>}
      {!error && books === null && <p role="status">Loading books…</p>}
      {books?.length === 0 && <p>No books available yet.</p>}
      {books?.length > 0 && (
        <ul>
          {books.map((book) => (
            <li key={book.id}>
              <BookCover book={book} />
              <h3>{book.title_en}<span lang="ti">{book.title_ti}</span></h3>
              <p>{book.author_en}<span lang="ti">{book.author_ti}</span></p>
              <p>UGX {book.price_ugx} · USD {book.price_usd}</p>
            </li>
          ))}
        </ul>
      )}
    </main>
  );
}
