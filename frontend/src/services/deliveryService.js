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
    options.headers = {};
    const csrf = csrfToken();
    if (csrf) options.headers["X-CSRF-Token"] = csrf;
    if (data !== undefined) {
      options.headers["Content-Type"] = "application/json";
      options.body = JSON.stringify(data);
    }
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

export function listDeliveries({ search = "", status = "", providerId = "", dateFrom = "", dateTo = "", sortBy = "created_at", sortDirection = "desc", page = 1, perPage = 20 } = {}) {
  const query = new URLSearchParams({ page: String(page), per_page: String(perPage), sort_by: sortBy, sort_direction: sortDirection });
  if (search) query.set("search", search);
  if (status) query.set("status", status);
  if (providerId) query.set("provider_id", providerId);
  if (dateFrom) query.set("date_from", dateFrom);
  if (dateTo) query.set("date_to", dateTo);
  return request(`/api/admin/deliveries?${query}`);
}

export const getDelivery = (id) => request(`/api/admin/deliveries/${encodeURIComponent(id)}`);
export const createDelivery = (data) => request("/api/admin/deliveries", "POST", data);
export const updateDelivery = (id, data) => request(`/api/admin/deliveries/${encodeURIComponent(id)}`, "PATCH", data);
export const changeDeliveryStatus = (id, data) => request(`/api/admin/deliveries/${encodeURIComponent(id)}/status`, "PATCH", data);
export const listDeliveryProviders = () => request("/api/admin/delivery-providers");
export const createDeliveryProvider = (data) => request("/api/admin/delivery-providers", "POST", data);
export const updateDeliveryProvider = (id, data) => request(`/api/admin/delivery-providers/${encodeURIComponent(id)}`, "PATCH", data);
export const deleteDeliveryProvider = (id) => request(`/api/admin/delivery-providers/${encodeURIComponent(id)}`, "DELETE");
