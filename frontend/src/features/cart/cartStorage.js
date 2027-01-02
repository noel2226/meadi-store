export const CART_STORAGE_KEY = "meadi-store-cart-v1";
export const CART_VERSION = 1;
export const MAX_CART_ITEMS = 100;
export const MAX_QUANTITY = 2147483647;

function createMergeId() {
  return globalThis.crypto?.randomUUID?.() || `guest-${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

export function normalizeCart(value) {
  if (!value || value.version !== CART_VERSION || !Array.isArray(value.items)) {
    return { version: CART_VERSION, currency: "UGX", items: [], merge_id: createMergeId() };
  }
  const quantities = new Map();
  for (const item of value.items.slice(0, MAX_CART_ITEMS)) {
    if (!Number.isSafeInteger(item?.book_id) || item.book_id < 1 ||
        !Number.isSafeInteger(item?.quantity) || item.quantity < 1 || item.quantity > MAX_QUANTITY) continue;
    const amount = (quantities.get(item.book_id) || 0) + item.quantity;
    if (amount <= MAX_QUANTITY) quantities.set(item.book_id, amount);
  }
  return {
    version: CART_VERSION,
    currency: value.currency === "USD" ? "USD" : "UGX",
    merge_id: typeof value.merge_id === "string" && /^[a-zA-Z0-9_-]{16,64}$/.test(value.merge_id) ? value.merge_id : createMergeId(),
    items: [...quantities].map(([book_id, quantity]) => ({ book_id, quantity })),
  };
}

export function readGuestCart(storage = globalThis.localStorage) {
  try {
    const raw = storage?.getItem(CART_STORAGE_KEY);
    if (!raw) return normalizeCart(null);
    return normalizeCart(JSON.parse(raw));
  } catch { return normalizeCart(null); }
}

export function writeGuestCart(value, storage = globalThis.localStorage) {
  const normalized = normalizeCart(value);
  try { storage?.setItem(CART_STORAGE_KEY, JSON.stringify(normalized)); } catch { /* Storage can be disabled or full. */ }
  return normalized;
}

export function clearGuestCart(storage = globalThis.localStorage) {
  try { storage?.removeItem(CART_STORAGE_KEY); } catch { /* Storage can be disabled. */ }
}

export function totalItems(items = []) {
  return items.reduce((sum, item) => sum + (Number.isSafeInteger(item.quantity) && item.quantity > 0 ? item.quantity : 0), 0);
}
