import { API_BASE_URL } from "./apiBase.js";

function csrfToken() {
  const cookie = document.cookie.split(";").map((part) => part.trim())
    .find((part) => part.startsWith("meadi_csrf="));
  if (!cookie) return null;
  try { return decodeURIComponent(cookie.slice("meadi_csrf=".length)); }
  catch { return null; }
}

async function request(path, method = "GET", data) {
  const options = { method, credentials: "include" };
  if (method !== "GET") {
    options.headers = { "Content-Type": "application/json" };
    const csrf = csrfToken();
    if (csrf) options.headers["X-CSRF-Token"] = csrf;
    options.body = JSON.stringify(data);
  }
  let response;
  try { response = await fetch(`${API_BASE_URL}${path}`, options); }
  catch { throw new Error("Cannot reach the Meadi Store server. Check your connection and try again."); }
  if (!response.ok) {
    const payload = await response.json().catch(() => null);
    const detail = payload?.detail;
    const fields = Object.fromEntries(Object.entries(detail?.json ?? {})
      .filter(([, errors]) => Array.isArray(errors))
      .map(([field, errors]) => [field, errors.join(" ")]));
    const message = typeof detail === "string" ? detail
      : Object.entries(fields).map(([field, value]) => `${field}: ${value}`).join(" ");
    const error = new Error(message || `Request failed (${response.status}).`);
    error.status = response.status;
    error.fields = fields;
    throw error;
  }
  return response.json();
}

export function listOrders({ search = "", status = "", paymentStatus = "", dateFrom = "", dateTo = "", customerId = "", page = 1, perPage = 20 } = {}) {
  const query = new URLSearchParams({ page: String(page), per_page: String(perPage) });
  if (search) query.set("search", search);
  if (status) query.set("status", status);
  if (paymentStatus) query.set("payment_status", paymentStatus);
  if (dateFrom) query.set("date_from", dateFrom);
  if (dateTo) query.set("date_to", dateTo);
  if (customerId) query.set("customer_id", customerId);
  return request(`/api/admin/orders?${query}`);
}

export const getOrder = (id) => request(`/api/admin/orders/${encodeURIComponent(id)}`);
export const createOrder = (data) => request("/api/admin/orders", "POST", data);
export const updateOrder = (id, data) => request(`/api/admin/orders/${encodeURIComponent(id)}`, "PATCH", data);
export const changeOrderStatus = (id, status) => request(`/api/admin/orders/${encodeURIComponent(id)}/status`, "PATCH", { status });
