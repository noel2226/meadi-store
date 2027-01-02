import { useState } from "react";
import { Link } from "react-router-dom";
import { BilingualCopy } from "../storefront/BilingualText.jsx";
import { useCart } from "./CartContext.jsx";
import CartItem from "./CartItem.jsx";
import CartSummary from "./CartSummary.jsx";
import "./Cart.css";

export default function CartPage() {
  const cart = useCart();
  const [confirmClear, setConfirmClear] = useState(false);
  const [clearing, setClearing] = useState(false);
  const [actionError, setActionError] = useState(false);
  async function clear() {
    if (!confirmClear) { setConfirmClear(true); return; }
    setClearing(true); setActionError(false);
    try { await cart.clearCart(); setConfirmClear(false); }
    catch { setActionError(true); }
    finally { setClearing(false); }
  }
  return <section className="store-container cart-page">
    <BilingualCopy as="h1" variant="heading" section="cart" id="title" />
    <BilingualCopy as="p" section="cart" id="introduction" />
    {cart.loading && <BilingualCopy as="p" role="status" className="store-message" section="cart" id="loading" />}
    {cart.error && <div role="alert" className="cart-error">{cart.error}
      {cart.authenticated && <button type="button" onClick={cart.retryMerge}><BilingualCopy section="cart" id="retryMerge" /></button>}
    </div>}
    {cart.notice === "merged" && cart.itemCount > 0 && <BilingualCopy as="p" role="status" className="cart-notice" section="cart" id="merged" />}
    {!cart.loading && cart.cartItems.length === 0 && <div className="cart-empty">
      <span className="cart-empty-icon" aria-hidden="true">▱</span>
      <BilingualCopy as="h2" variant="title" section="cart" id="emptyTitle" />
      <BilingualCopy as="p" section="cart" id="emptyBody" />
      <Link to="/books" className="store-button store-button-gold"><BilingualCopy section="cart" id="continueShopping" /></Link>
    </div>}
    {cart.cartItems.length > 0 && <div className="cart-layout">
      <div className="cart-items-column">
        <div className="cart-currency"><label htmlFor="cart-currency"><BilingualCopy section="cart" id="currency" /></label>
          <select id="cart-currency" value={cart.currency} onChange={(event) => cart.setCurrency(event.target.value).catch(() => {})}>
            <option value="UGX">UGX</option><option value="USD">USD</option>
          </select></div>
        {cart.cartItems.map((item) => <CartItem key={item.id} item={item} currency={cart.currency}
          updateQuantity={cart.updateQuantity} removeItem={cart.removeItem} disabled={cart.loading} />)}
        {confirmClear && <div className="cart-confirm" role="group">
          <BilingualCopy as="p" section="cart" id="confirmClear" />
          <button type="button" disabled={clearing} onClick={clear}><BilingualCopy section="cart" id="confirm" /></button>
          <button type="button" disabled={clearing} onClick={() => setConfirmClear(false)}><BilingualCopy section="cart" id="cancel" /></button>
        </div>}
        {actionError && <BilingualCopy as="p" role="alert" className="cart-error" section="cart" id="updateError" />}
        <Link to="/books" className="cart-continue"><BilingualCopy section="cart" id="continueShopping" /></Link>
      </div>
      <CartSummary subtotal={cart.subtotal} currency={cart.currency} onClear={clear} clearing={clearing} disabled={cart.loading}
        available={cart.cartItems.length > 0 && cart.cartItems.every((item) => item.available)} />
    </div>}
  </section>;
}
