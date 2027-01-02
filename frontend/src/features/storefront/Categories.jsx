import { Link } from "react-router-dom";
import { BilingualCopy } from "./BilingualText.jsx";
import { categoriesFromBooks } from "./catalogData.js";
import usePublicBooks from "./usePublicBooks.js";

export default function Categories({ initialBooks = null }) {
  const { books, loading, error, retry } = usePublicBooks(initialBooks);
  const categories = categoriesFromBooks(books || []);
  return <section className="store-container store-info-page"><div className="store-page-intro"><BilingualCopy as="h1" section="categories" id="title" variant="heading" />
    <BilingualCopy as="p" section="categories" id="introduction" /></div>
    {loading && <BilingualCopy as="p" role="status" section="categories" id="loading" />}
    {error && <div role="alert" className="store-message"><BilingualCopy as="p" section="categories" id="error" /><button type="button" onClick={retry}><BilingualCopy section="catalog" id="retry" /></button></div>}
    {!loading && !error && !categories.length && <BilingualCopy as="p" className="store-message" section="categories" id="empty" />}
    {!loading && !error && categories.length > 0 && <div className="store-category-grid">{categories.map((item) => <Link key={item.name} to={`/books?${new URLSearchParams({ category: item.name })}`}>
      <strong data-translation-pending="category">{item.name}</strong><BilingualCopy section="categories" id="books" params={{ count: item.count }} /><span aria-hidden="true">↗</span>
    </Link>)}</div>}
  </section>;
}
