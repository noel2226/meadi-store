import { API_BASE_URL } from "./apiBase.js";

function csrfToken() {
  const entry = document.cookie.split(";").map((part) => part.trim()).find((part) => part.startsWith("meadi_csrf="));
  if (!entry) return null;
  try { return decodeURIComponent(entry.slice(11)); } catch { return null; }
}

async function request(path, method = "GET", data) {
  const headers = {};
  if (data !== undefined) headers["Content-Type"] = "application/json";
  if (method !== "GET") {
    const token = csrfToken();
    if (token) headers["X-CSRF-Token"] = token;
  }
  let response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      method, credentials: "include", headers,
      ...(data === undefined ? {} : { body: JSON.stringify(data) }),
    });
  } catch { throw new Error("Cannot reach the Meadi Store server."); }
  if (!response.ok) {
    const payload = await response.json().catch(() => null);
    const error = new Error(typeof payload?.detail === "string" ? payload.detail : `Cart request failed (${response.status}).`);
    error.status = response.status;
    throw error;
  }
  return response.status === 204 ? null : response.json();
}

export const getCustomerCart = () => request("/api/customer/cart");
export const addCustomerCartItem = (book_id, quantity) => request("/api/customer/cart/items", "POST", { book_id, quantity });
export const updateCustomerCartItem = (id, quantity) => request(`/api/customer/cart/items/${encodeURIComponent(id)}`, "PATCH", { quantity });
export const removeCustomerCartItem = (id) => request(`/api/customer/cart/items/${encodeURIComponent(id)}`, "DELETE");
export const clearCustomerCart = () => request("/api/customer/cart", "DELETE");
export const setCustomerCartCurrency = (currency) => request("/api/customer/cart/currency", "PATCH", { currency });
export const mergeCustomerCart = (items, currency, merge_id) => request("/api/customer/cart/merge", "POST", { items, currency, merge_id });
