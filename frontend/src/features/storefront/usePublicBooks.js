import { useEffect, useState } from "react";
import { getPublicBooks } from "../../services/bookService.js";

export default function usePublicBooks(initialBooks = null) {
  const [books, setBooks] = useState(initialBooks);
  const [loading, setLoading] = useState(initialBooks === null);
  const [error, setError] = useState(false);
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    if (initialBooks !== null && revision === 0) return undefined;
    let active = true;
    setLoading(true); setError(false);
    getPublicBooks().then((records) => { if (active) setBooks(records); })
      .catch(() => { if (active) setError(true); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [initialBooks, revision]);
  return { books, loading, error, retry: () => setRevision((value) => value + 1) };
}
