import { Link } from "react-router-dom";
import { coverImageUrl } from "../../services/apiBase.js";
import BilingualText, { BilingualCopy } from "./BilingualText.jsx";
import { text } from "./translations.js";
import { useState } from "react";
import { Link as RouterLink } from "react-router-dom";
import { useOptionalCart } from "../cart/CartContext.jsx";

export function AddToCart({ book }) {
  const cart = useOptionalCart();
  const [pending, setPending] = useState(false);
  const [added, setAdded] = useState(false);
  const [failure, setFailure] = useState(false);
  const available = book.is_active && book.stock_quantity > 0;
  async function add() {
    if (!cart || pending) return;
    setPending(true); setFailure(false); setAdded(false);
    try { await cart.addItem(book); setAdded(true); }
    catch { setFailure(true); }
    finally { setPending(false); }
  }
  return <div className="store-add-cart-wrap">
    <button type="button" className="store-cart-action" disabled={!available || pending} onClick={add}>
      <BilingualCopy section="cart" id={pending ? "adding" : added ? "added" : "add"} />
    </button>
    {added && <RouterLink to="/cart" className="store-cart-feedback"><BilingualCopy section="cart" id="viewCart" /></RouterLink>}
    {failure && <BilingualCopy as="p" role="alert" className="store-cart-inline-error" section="cart" id="addError" />}
  </div>;
}

export function price(value, currency) {
  const amount = Number(value);
  return `${currency} ${amount.toLocaleString(undefined, { minimumFractionDigits: currency === "USD" ? 2 : 0, maximumFractionDigits: 2 })}`;
}

export function BookArtwork({ book, large = false }) {
  const url = coverImageUrl(book.cover_image_url);
  return <div className={`store-book-art${large ? " store-book-art-large" : ""}`}>
    {url ? <img src={url} alt={book.title_ti || book.title_en} loading="lazy" />
      : <div className="store-cover-unavailable" role="img" aria-label={text("books", "noCover")}><span aria-hidden="true">M</span><BilingualCopy section="books" id="noCover" /></div>}
  </div>;
}

export default function BookCard({ book }) {
  const href = `/books/${encodeURIComponent(book.slug)}`;
  return <article className="store-book-card"><Link to={href} className="store-book-image-link" aria-label={book.title_ti || book.title_en}><BookArtwork book={book} /></Link>
    <div className="store-book-card-content"><span className="store-category" data-translation-pending="category">{book.category}</span>
      <h3><Link to={href}><BilingualText ti={book.title_ti} en={book.title_en} variant="title" /></Link></h3>
      <div className="store-book-author"><BilingualCopy section="books" id="author" /><BilingualText ti={book.author_ti} en={book.author_en} /></div>
      <div className="store-book-meta"><BilingualCopy section="books" id={book.book_format === "ebook" ? "ebook" : "physical"} />
        <BilingualCopy section="books" id={book.stock_quantity > 0 ? "available" : "unavailable"} /></div>
      <div className="store-book-prices"><span>{price(book.price_ugx, "UGX")}</span><span>{price(book.price_usd, "USD")}</span></div>
      <Link className="store-book-action" to={href}><BilingualCopy section="books" id="viewDetails" /><span aria-hidden="true">↗</span></Link>
      <AddToCart book={book} />
    </div>
  </article>;
}
