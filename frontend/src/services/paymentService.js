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

export function listPayments({ search = "", orderId = "", status = "", methodId = "", currency = "", dateFrom = "", dateTo = "", page = 1, perPage = 20 } = {}) {
  const query = new URLSearchParams({ page: String(page), per_page: String(perPage) });
  if (search) query.set("search", search);
  if (orderId) query.set("order_id", orderId);
  if (status) query.set("status", status);
  if (methodId) query.set("method_id", methodId);
  if (currency) query.set("currency", currency);
  if (dateFrom) query.set("date_from", dateFrom);
  if (dateTo) query.set("date_to", dateTo);
  return request(`/api/admin/payments?${query}`);
}
export const paymentStats = () => request("/api/admin/payments/stats");
export const getPayment = (id) => request(`/api/admin/payments/${encodeURIComponent(id)}`);
export const paymentHistory = (id) => request(`/api/admin/payments/${encodeURIComponent(id)}/history`);
export const recordPayment = (data) => request("/api/admin/payments", "POST", data);
export const verifyPayment = (id, data) => request(`/api/admin/payments/${encodeURIComponent(id)}/verify`, "POST", data);
export const changePaymentStatus = (id, data) => request(`/api/admin/payments/${encodeURIComponent(id)}/status`, "PATCH", data);
export const recordRefund = (id, data) => request(`/api/admin/payments/${encodeURIComponent(id)}/refunds`, "POST", data);
export const verifyRefund = (id, data) => request(`/api/admin/payments/refunds/${encodeURIComponent(id)}/verify`, "POST", data);
export const changeRefundStatus = (id, data) => request(`/api/admin/payments/refunds/${encodeURIComponent(id)}/status`, "PATCH", data);
export function listRefunds({ paymentId = "", page = 1, perPage = 20 } = {}) {
  const query = new URLSearchParams({ page: String(page), per_page: String(perPage) });
  if (paymentId) query.set("payment_id", paymentId);
  return request(`/api/admin/payments/refunds?${query}`);
}
export const listPaymentMethods = () => request("/api/admin/payments/methods");
export const createPaymentMethod = (data) => request("/api/admin/payments/methods", "POST", data);
export const updatePaymentMethod = (id, data) => request(`/api/admin/payments/methods/${encodeURIComponent(id)}`, "PATCH", data);
export const setPaymentMethodEnabled = (id, enabled) => request(`/api/admin/payments/methods/${encodeURIComponent(id)}/enabled`, "PATCH", { is_enabled: enabled });
export const orderPaymentTotals = (orderId) => request(`/api/admin/orders/${encodeURIComponent(orderId)}/payment-totals`);
