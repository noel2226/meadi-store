import { API_BASE_URL } from "./apiBase.js";

function csrfToken() {
  const cookie = document.cookie.split(";").map((part) => part.trim())
    .find((part) => part.startsWith("meadi_csrf="));
  if (!cookie) return null;
  try {
    return decodeURIComponent(cookie.slice("meadi_csrf=".length));
  } catch {
    return null;
  }
}

function apiError(status, detail) {
  const fields = Object.fromEntries(
    Object.entries(detail?.json ?? {}).filter(([, messages]) => Array.isArray(messages))
      .map(([field, messages]) => [field, messages.join(" ")]),
  );
  const message = typeof detail === "string"
    ? detail
    : Object.entries(fields).map(([field, text]) => `${field.replaceAll("_", " ")}: ${text}`).join(" ");
  const error = new Error(message || `The request failed with status ${status}.`);
  error.fields = fields;
  error.status = status;
  return error;
}

async function requestInventory(path, method = "GET", payload) {
  const options = { method, credentials: "include" };
  if (payload !== undefined) {
    options.headers = { "Content-Type": "application/json" };
    const token = csrfToken();
    if (token) options.headers["X-CSRF-Token"] = token;
    options.body = JSON.stringify(payload);
  }
  let response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, options);
  } catch {
    throw new Error("Cannot reach the Meadi Store server. Check your connection and try again.");
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw apiError(response.status, body?.detail);
  }
  return response.json();
}

export function getInventory({ search = "", status = "" } = {}) {
  const query = new URLSearchParams();
  if (search) query.set("search", search);
  if (status) query.set("status", status);
  const suffix = query.size ? `?${query}` : "";
  return requestInventory(`/api/admin/inventory${suffix}`);
}

export function getBookInventory(bookId) {
  return requestInventory(`/api/admin/inventory/${encodeURIComponent(bookId)}`);
}

export function getInventoryMovements({ bookId, offset = 0, limit = 20 } = {}) {
  const query = new URLSearchParams({ offset: String(offset), limit: String(limit) });
  if (bookId != null) query.set("book_id", String(bookId));
  return requestInventory(`/api/admin/inventory/movements?${query}`);
}

export function adjustInventory(bookId, adjustment) {
  return requestInventory(`/api/admin/inventory/${encodeURIComponent(bookId)}/adjust`, "POST", adjustment);
}

export function updateLowStockThreshold(bookId, lowStockThreshold) {
  return requestInventory(`/api/admin/inventory/${encodeURIComponent(bookId)}/threshold`,
    "PATCH", { low_stock_threshold: lowStockThreshold });
}
