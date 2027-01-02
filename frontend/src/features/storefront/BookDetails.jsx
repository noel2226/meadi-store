import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { getPublicBook } from "../../services/bookService.js";
import BilingualText, { BilingualCopy } from "./BilingualText.jsx";
import { AddToCart, BookArtwork, price } from "./BookCard.jsx";

export default function BookDetails({ initialBook = null }) {
  const { slug } = useParams();
  const [book, setBook] = useState(initialBook?.slug === slug ? initialBook : null);
  const [loading, setLoading] = useState(!book);
  const [error, setError] = useState(null);
  const [revision, setRevision] = useState(0);
  const currentBook = book?.slug === slug ? book : null;
  useEffect(() => {
    if (initialBook?.slug === slug && revision === 0) return undefined;
    let active = true;
    setBook(null); setLoading(true); setError(null);
    getPublicBook(slug).then((record) => { if (active) setBook(record); })
      .catch((failure) => { if (active) setError(failure.status === 404 ? "missing" : "error"); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [slug, initialBook, revision]);
  return <section className="store-container store-detail-page"><Link className="store-back-link" to="/books"><span aria-hidden="true">←</span><BilingualCopy section="detail" id="back" /></Link>
    {loading && <BilingualCopy as="p" role="status" className="store-message" section="detail" id="loading" />}
    {error && <div className="store-message" role="alert"><BilingualCopy as="p" section="detail" id={error} />
      {error !== "missing" && <button type="button" onClick={() => setRevision((value) => value + 1)}><BilingualCopy section="detail" id="retry" /></button>}</div>}
    {!loading && !error && currentBook && <div className="store-detail-grid"><BookArtwork book={currentBook} large />
      <div className="store-detail-main"><span className="store-category" data-translation-pending="category">{currentBook.category}</span>
        <BilingualText as="h1" ti={currentBook.title_ti} en={currentBook.title_en} variant="hero" />
        <div className="store-detail-author"><BilingualCopy section="books" id="author" /><BilingualText ti={currentBook.author_ti} en={currentBook.author_en} /></div>
        <div className="store-detail-prices"><BilingualCopy as="h2" section="books" id="prices" variant="heading" />
          <strong>{price(currentBook.price_ugx, "UGX")}</strong><strong>{price(currentBook.price_usd, "USD")}</strong></div>
        <AddToCart book={currentBook} />
        <dl className="store-detail-meta"><div><dt><BilingualCopy section="books" id="format" /></dt><dd><BilingualCopy section="books" id={currentBook.book_format === "ebook" ? "ebook" : "physical"} /></dd></div>
          <div><dt><BilingualCopy section="books" id="availability" /></dt><dd><BilingualCopy section="books" id={currentBook.stock_quantity > 0 ? "available" : "unavailable"} /></dd></div>
          <div><dt><BilingualCopy section="books" id="category" /></dt><dd data-translation-pending="category">{currentBook.category}</dd></div>
          {currentBook.pages != null && <div><dt><BilingualCopy section="books" id="pages" /></dt><dd>{currentBook.pages}</dd></div>}
        </dl>
        <div className="store-detail-description"><BilingualCopy as="h2" section="books" id="description" variant="heading" />
          <BilingualText as="p" ti={currentBook.description_ti} en={currentBook.description_en} /></div>
      </div></div>}
  </section>;
}
