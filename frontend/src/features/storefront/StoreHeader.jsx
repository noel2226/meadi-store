import { useEffect, useState } from "react";
import { Link, NavLink, useLocation, useNavigate } from "react-router-dom";
import { BilingualCopy } from "./BilingualText.jsx";
import { inlineText, text } from "./translations.js";
import { useOptionalCart } from "../cart/CartContext.jsx";
import { useCustomer } from "./CustomerContext.jsx";

const links = [
  ["home", "/"], ["books", "/books"], ["categories", "/categories"],
  ["about", "/about"], ["contact", "/contact"], ["faq", "/faq"],
];

export default function StoreHeader() {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const location = useLocation();
  const navigate = useNavigate();
  const cart = useOptionalCart();
  const { customer, checking, logout } = useCustomer();
  const [logoutPending, setLogoutPending] = useState(false);
  const [logoutError, setLogoutError] = useState(false);
  useEffect(() => { setOpen(false); }, [location.pathname, location.search]);
  function search(event) {
    event.preventDefault();
    const searchTerm = query.trim();
    navigate(searchTerm ? `/books?${new URLSearchParams({ search: searchTerm })}` : "/books");
  }
  async function signOut() {
    if (logoutPending) return;
    setLogoutPending(true); setLogoutError(false);
    try { await logout(); navigate("/", { replace: true }); }
    catch { setLogoutError(true); }
    finally { setLogoutPending(false); }
  }
  return <header className="store-header">
    <div className="store-header-inner">
      <Link className="store-brand" to="/" aria-label="Meadi Store"><span className="store-brand-mark" aria-hidden="true">M</span><span>Meadi <em>Store</em></span></Link>
      <button type="button" className="store-menu-button" aria-expanded={open} aria-controls="store-navigation" onClick={() => setOpen((value) => !value)}>
        <span aria-hidden="true" className="store-menu-lines"><i /><i /><i /></span><BilingualCopy section="navigation" id={open ? "closeMenu" : "menu"} />
      </button>
      <div id="store-navigation" className={`store-header-content${open ? " is-open" : ""}`}>
        <nav aria-label={text("navigation", "menu")} className="store-navigation">{links.map(([id, href]) =>
          <NavLink key={id} to={href} end={href === "/"} className="store-nav-link"><BilingualCopy section="navigation" id={id} /></NavLink>)}</nav>
        <div className="store-header-tools"><form role="search" className="store-search" onSubmit={search}>
          <label htmlFor="store-search-input"><BilingualCopy section="navigation" id="search" /></label>
          <div className="store-search-control"><input id="store-search-input" type="search" value={query} onChange={(event) => setQuery(event.target.value)} maxLength="255" />
            <button type="submit" aria-label={inlineText("navigation", "searchButton")}><svg aria-hidden="true" viewBox="0 0 24 24" width="20" height="20"><circle cx="10.5" cy="10.5" r="6.5" fill="none" stroke="currentColor" strokeWidth="2" /><path d="m15.5 15.5 5 5" fill="none" stroke="currentColor" strokeWidth="2" /></svg></button></div>
        </form>
          {!checking && customer ? <><Link to="/account" className="store-tool-link store-customer-link">
            <svg aria-hidden="true" viewBox="0 0 24 24" width="21" height="21"><circle cx="12" cy="8" r="4" fill="none" stroke="currentColor" strokeWidth="1.8" /><path d="M4 21c0-4.5 3-7 8-7s8 2.5 8 7" fill="none" stroke="currentColor" strokeWidth="1.8" /></svg>
            <span className="store-customer-name">{[customer.first_name, customer.last_name].filter(Boolean).join(" ") || customer.email}</span>
            <BilingualCopy section="navigation" id="myAccount" /></Link>
            <button type="button" className="store-header-logout" disabled={logoutPending} onClick={signOut}>
              <BilingualCopy section="navigation" id={logoutPending ? "loggingOut" : "logout"} />
            </button>
          </> : !checking && <><Link to="/login" className="store-tool-link"><BilingualCopy section="navigation" id="login" /></Link>
            <Link to="/register" className="store-tool-link"><BilingualCopy section="navigation" id="register" /></Link></>}
          <Link to="/cart" className="store-tool-link store-cart-link" aria-label={`${text("navigation", "cart")}: ${cart?.itemCount || 0}`}><span className="store-cart-icon"><svg aria-hidden="true" viewBox="0 0 24 24" width="22" height="22"><path d="M3 4h2l2 12h12l2-9H6M9 20h.01M18 20h.01" fill="none" stroke="currentColor" strokeLinecap="round" strokeLinejoin="round" strokeWidth="1.8" /></svg><span className="store-cart-count" aria-live="polite">{cart?.itemCount || 0}</span></span><BilingualCopy section="navigation" id="cart" /></Link>
        </div>
      </div>
      {logoutError && <p role="alert" className="store-header-error"><BilingualCopy section="navigation" id="logoutError" /></p>}
    </div>
  </header>;
}
