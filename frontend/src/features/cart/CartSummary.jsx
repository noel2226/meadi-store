import { BilingualCopy } from "../storefront/BilingualText.jsx";
import { Link } from "react-router-dom";
import { price } from "../storefront/BookCard.jsx";

export default function CartSummary({ subtotal, currency, onClear, clearing, disabled, available }) {
  return <aside className="cart-summary">
    <BilingualCopy as="h2" variant="title" section="cart" id="subtotal" />
    <strong className="cart-summary-total">{price(subtotal, currency)}</strong>
    {available ? <Link to="/checkout" className="store-button store-button-gold cart-checkout"><BilingualCopy section="cart" id="checkout" /></Link>
      : <><button type="button" className="store-button store-button-gold cart-checkout" disabled><BilingualCopy section="cart" id="checkout" /></button>
        <BilingualCopy as="p" section="cart" id="checkoutUnavailable" /></>}
    <button type="button" className="cart-clear" disabled={disabled || clearing} onClick={onClear}>
      <BilingualCopy section="cart" id={clearing ? "confirm" : "clear"} />
    </button>
  </aside>;
}
