import { createContext, useContext, useEffect, useMemo, useRef, useState } from "react";
import { useCustomer } from "../storefront/CustomerContext.jsx";
import { getPublicBooks } from "../../services/bookService.js";
import {
  addCustomerCartItem, clearCustomerCart, getCustomerCart, mergeCustomerCart,
  removeCustomerCartItem, setCustomerCartCurrency, updateCustomerCartItem,
} from "../../services/cartService.js";
import { clearGuestCart, normalizeCart, readGuestCart, totalItems, writeGuestCart } from "./cartStorage.js";

const CartContext = createContext(null);

function guestSubtotal(items, currency) {
  const cents = items.reduce((sum, item) => {
    const price = currency === "UGX" ? item.book?.price_ugx : item.book?.price_usd;
    return item.available && price != null ? sum + Math.round(Number(price) * 100) * item.quantity : sum;
  }, 0);
  return cents / 100;
}

export function CartProvider({ children }) {
  const { customer, checking } = useCustomer();
  const [guest, setGuest] = useState(readGuestCart);
  const [serverCart, setServerCart] = useState(null);
  const [serverCartOwner, setServerCartOwner] = useState(null);
  const [catalog, setCatalog] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [errorOwner, setErrorOwner] = useState(null);
  const [notice, setNotice] = useState("");
  const [syncRevision, setSyncRevision] = useState(0);
  const syncRef = useRef({ key: null, promise: null });
  const customerId = customer?.account_id ?? null;

  useEffect(() => { setGuest(readGuestCart()); }, []);
  useEffect(() => { writeGuestCart(guest); }, [guest]);

  useEffect(() => {
    let active = true;
    getPublicBooks().then((books) => { if (active) setCatalog(Array.isArray(books) ? books : []); })
      .catch(() => { if (active) setCatalog([]); });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    if (checking) return undefined;
    let active = true;
    if (!customerId) {
      syncRef.current = { key: null, promise: null };
      setServerCart(null);
      setServerCartOwner(null);
      setLoading(false);
      return undefined;
    }
    const key = String(customerId);
    setLoading(true);
    setError("");
    setErrorOwner(customerId);
    if (syncRef.current.key !== key || !syncRef.current.promise) {
      const stored = readGuestCart();
      const promise = (async () => {
        const cart = stored.items.length
          ? await mergeCustomerCart(stored.items, stored.currency, stored.merge_id)
          : await getCustomerCart();
        if (stored.items.length) clearGuestCart();
        return { cart, merged: stored.items.length > 0 };
      })();
      syncRef.current = { key, promise };
    }
    syncRef.current.promise.then(({ cart, merged }) => {
      if (active) {
        setServerCart(cart);
        setServerCartOwner(customerId);
        setGuest(normalizeCart(null));
        if (merged) setNotice("merged");
      }
    }).catch((failure) => { if (active) {
      setServerCart(null); setServerCartOwner(customerId);
      setError(failure.message); setErrorOwner(customerId);
    } })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [checking, customerId, syncRevision]);

  const guestItems = useMemo(() => {
    const byId = new Map(catalog.map((book) => [book.id, book]));
    return guest.items.map((item) => {
      const book = byId.get(item.book_id) || null;
      const price = guest.currency === "UGX" ? book?.price_ugx : book?.price_usd;
      const available = Boolean(book?.is_active && book.stock_quantity >= item.quantity && price != null);
      return { ...item, id: item.book_id, book_id: item.book_id, book, available,
        unit_price: price == null ? "0" : String(price),
        line_subtotal: price == null ? "0" : (Math.round(Number(price) * 100) * item.quantity / 100).toFixed(2),
        title_en: book?.title_en || "", title_ti: book?.title_ti || "", author_en: book?.author_en || "", author_ti: book?.author_ti || "",
        book_format: book?.book_format || "", cover_image_url: book?.cover_image_url || null,
        stock_quantity: book?.stock_quantity ?? 0, is_active: Boolean(book?.is_active), slug: book?.slug || "" };
    });
  }, [guest, catalog]);

  const authenticated = Boolean(customerId) && !checking;
  const cartLoading = loading || (authenticated && serverCartOwner !== customerId);
  const visibleServerCart = serverCartOwner === customerId ? serverCart : null;
  const visibleError = errorOwner === (authenticated ? customerId : null) ? error : "";
  const cartItems = authenticated ? (visibleServerCart?.items || []) : guestItems;
  const currency = authenticated ? (visibleServerCart?.currency || "UGX") : guest.currency;
  const itemCount = authenticated ? (visibleServerCart?.item_count || 0) : totalItems(guest.items);
  const subtotal = authenticated ? Number(visibleServerCart?.subtotal || 0) : guestSubtotal(guestItems, currency);

  async function run(operation) {
    setError(""); setErrorOwner(authenticated ? customerId : null); setNotice("");
    try {
      const result = await operation();
      if (authenticated) { setServerCart(result); setServerCartOwner(customerId); }
      return result;
    } catch (failure) { setError(failure.message || "Cart update failed."); setErrorOwner(authenticated ? customerId : null); throw failure; }
  }

  async function addItem(book, quantity = 1) {
    if (!Number.isSafeInteger(quantity) || quantity < 1 || quantity > 2147483647) throw new Error("Enter a valid quantity.");
    if (!book?.is_active || book.stock_quantity < quantity) throw new Error("This book is not available in that quantity.");
    if ((currency === "UGX" ? book.price_ugx : book.price_usd) == null) throw new Error(`This book has no ${currency} price.`);
    if (authenticated) return run(() => addCustomerCartItem(book.id, quantity));
    const current = normalizeCart(guest);
    const existing = current.items.find((item) => item.book_id === book.id);
    const total = quantity + (existing?.quantity || 0);
    if (total > book.stock_quantity) throw new Error("Requested quantity exceeds available stock.");
    setGuest(normalizeCart({ ...current, items: existing
      ? current.items.map((item) => item.book_id === book.id ? { ...item, quantity: total } : item)
      : [...current.items, { book_id: book.id, quantity }] }));
    setNotice("added");
  }

  async function updateQuantity(item, quantity) {
    if (!Number.isSafeInteger(quantity) || quantity < 1 || quantity > 2147483647) throw new Error("Enter a valid quantity.");
    if (authenticated) return run(() => updateCustomerCartItem(item.id, quantity));
    if (!item.book || !item.book.is_active || item.book.stock_quantity < quantity) throw new Error("Requested quantity exceeds available stock.");
    const price = currency === "UGX" ? item.book.price_ugx : item.book.price_usd;
    if (price == null) throw new Error(`This book has no ${currency} price.`);
    setGuest((current) => normalizeCart({ ...current, items: current.items.map((entry) => entry.book_id === item.book_id ? { ...entry, quantity } : entry) }));
  }

  async function removeItem(item) {
    if (authenticated) return run(() => removeCustomerCartItem(item.id));
    setGuest((current) => normalizeCart({ ...current, items: current.items.filter((entry) => entry.book_id !== item.book_id) }));
  }

  async function clearCart() {
    if (authenticated) return run(() => clearCustomerCart());
    setGuest((current) => normalizeCart({ ...current, items: [] }));
  }

  function orderPlaced() {
    if (authenticated && serverCartOwner === customerId) setServerCart((current) => current ? { ...current, items: [], item_count: 0, subtotal: "0.00" } : current);
  }

  async function setCurrency(next) {
    if (!["UGX", "USD"].includes(next)) throw new Error("Choose UGX or USD.");
    if (authenticated) return run(() => setCustomerCartCurrency(next));
    if (guestItems.some((item) => item.book && (next === "UGX" ? item.book.price_ugx : item.book.price_usd) == null)) {
      throw new Error(`A book in your cart has no ${next} price.`);
    }
    setGuest((current) => normalizeCart({ ...current, currency: next }));
  }

  function retryMerge() {
    syncRef.current = { key: null, promise: null };
    setError("");
    setErrorOwner(customerId);
    setLoading(true);
    setSyncRevision((value) => value + 1);
  }

  const value = { cartItems, itemCount, subtotal, currency, loading: cartLoading, error: visibleError, notice,
    addItem, updateQuantity, removeItem, clearCart, setCurrency, orderPlaced,
    clearError: () => setError(""), clearNotice: () => setNotice(""), retryMerge, authenticated };
  return <CartContext.Provider value={value}>{children}</CartContext.Provider>;
}

export function useCart() {
  const context = useContext(CartContext);
  if (!context) throw new Error("CartProvider is required");
  return context;
}

export function useOptionalCart() { return useContext(CartContext); }
