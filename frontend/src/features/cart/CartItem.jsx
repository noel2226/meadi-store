import { useState } from "react";
import { Link } from "react-router-dom";
import { coverImageUrl } from "../../services/apiBase.js";
import BilingualText, { BilingualCopy } from "../storefront/BilingualText.jsx";
import { text } from "../storefront/translations.js";
import { price } from "../storefront/BookCard.jsx";

export default function CartItem({ item, currency, updateQuantity, removeItem, disabled = false }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);
  const [quantity, setQuantity] = useState(String(item.quantity));
  const cover = coverImageUrl(item.cover_image_url);
  async function update(value) {
    if (busy || !Number.isSafeInteger(value) || value < 1) return;
    setQuantity(String(value));
    setBusy(true); setError(false);
    try { await updateQuantity(item, value); }
    catch { setError(true); setQuantity(String(item.quantity)); }
    finally { setBusy(false); }
  }
  async function remove() {
    if (busy) return;
    setBusy(true); setError(false);
    try { await removeItem(item); } catch { setError(true); }
    finally { setBusy(false); }
  }
  return <article className={`cart-item${item.available ? "" : " is-unavailable"}`}>
    <div className="cart-item-cover">{cover ? <img src={cover} alt={item.title_ti || item.title_en} /> : <span aria-hidden="true">M</span>}</div>
    <div className="cart-item-details">
      {item.slug ? <Link className="cart-item-title" to={`/books/${encodeURIComponent(item.slug)}`}><BilingualText ti={item.title_ti} en={item.title_en} variant="title" /></Link>
        : <strong><BilingualCopy section="cart" id="missing" /></strong>}
      {(item.title_en || item.author_en || item.author_ti) && <p><BilingualText ti={item.author_ti} en={item.author_en} /></p>}
      {item.book_format && <p className="cart-item-format"><BilingualCopy section="cart" id="format" />: <BilingualCopy section="books" id={item.book_format === "ebook" ? "ebook" : "physical"} /></p>}
      <p className={item.available ? "cart-availability" : "cart-availability unavailable"}>
        <BilingualCopy section="cart" id={item.available ? "available" : "unavailable"} />
        {item.stock_quantity > 0 && <span> · <BilingualCopy section="cart" id="stock" params={{ count: item.stock_quantity }} /></span>}
      </p>
      <div className="cart-item-pricing"><span><BilingualCopy section="cart" id="unitPrice" />: {price(item.unit_price, currency)}</span>
        <strong><BilingualCopy section="cart" id="lineSubtotal" />: {price(item.line_subtotal, currency)}</strong></div>
      <div className="cart-item-actions"><label><BilingualCopy section="cart" id="quantity" />
        <span className="cart-quantity-control"><button type="button" aria-label={text("cart", "decrease")} disabled={disabled || busy || item.quantity <= 1 || !item.is_active} onClick={() => update(item.quantity - 1)}>−</button>
          <input type="number" min="1" max="2147483647" inputMode="numeric" value={quantity} disabled={disabled || busy || !item.is_active}
            onChange={(event) => setQuantity(event.target.value)}
            onBlur={() => { const value = Number(quantity); if (Number.isSafeInteger(value) && value > 0 && value !== item.quantity) update(value); else setQuantity(String(item.quantity)); }}
            onKeyDown={(event) => { if (event.key === "Enter") event.currentTarget.blur(); }} />
          <button type="button" aria-label={text("cart", "increase")} disabled={disabled || busy || !item.available} onClick={() => update(item.quantity + 1)}>+</button></span></label>
        <button type="button" className="cart-remove" disabled={disabled || busy} onClick={remove}><BilingualCopy section="cart" id="remove" /></button>
      </div>
      {error && <p role="alert" className="cart-error"><BilingualCopy section="cart" id="updateError" /></p>}
    </div>
  </article>;
}
