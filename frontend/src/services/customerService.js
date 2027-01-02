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
  if (data !== undefined) {
    options.headers = { "Content-Type": "application/json" };
    const csrf = csrfToken();
    if (csrf) options.headers["X-CSRF-Token"] = csrf;
    options.body = JSON.stringify(data);
  } else if (method !== "GET") {
    const csrf = csrfToken();
    if (csrf) options.headers = { "X-CSRF-Token": csrf };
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
      : Object.entries(fields).map(([field, message]) => `${field}: ${message}`).join(" ");
    const error = new Error(message || `Request failed (${response.status}).`);
    error.status = response.status;
    error.fields = fields;
    throw error;
  }
  return response.status === 204 ? undefined : response.json();
}

export function listCustomers({ search = "", status = "", page = 1, perPage = 20 } = {}) {
  const query = new URLSearchParams({ page: String(page), per_page: String(perPage) });
  if (search) query.set("search", search);
  if (status) query.set("status", status);
  return request(`/api/admin/customers?${query}`);
}
export const getCustomer = (id) => request(`/api/admin/customers/${encodeURIComponent(id)}`);
export const createCustomer = (data) => request("/api/admin/customers", "POST", data);
export const updateCustomer = (id, data) => request(`/api/admin/customers/${encodeURIComponent(id)}`, "PATCH", data);
export const setCustomerStatus = (id, status) => request(`/api/admin/customers/${encodeURIComponent(id)}/status`, "PATCH", { status });
export const addCustomerAddress = (id, data) => request(`/api/admin/customers/${encodeURIComponent(id)}/addresses`, "POST", data);
export const updateCustomerAddress = (id, addressId, data) => request(`/api/admin/customers/${encodeURIComponent(id)}/addresses/${encodeURIComponent(addressId)}`, "PATCH", data);
export const deleteCustomerAddress = (id, addressId) => request(`/api/admin/customers/${encodeURIComponent(id)}/addresses/${encodeURIComponent(addressId)}`, "DELETE");
