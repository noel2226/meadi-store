import { API_BASE_URL } from "./apiBase.js";
import { login as loginRequest, logout as logoutRequest } from "./authService.js";

function csrf() {
  const entry = document.cookie.split(";").map((item) => item.trim()).find((item) => item.startsWith("meadi_csrf="));
  if (!entry) return null;
  try { return decodeURIComponent(entry.slice(11)); } catch { return null; }
}

async function request(path, method = "GET", data) {
  const headers = {};
  if (data !== undefined) headers["Content-Type"] = "application/json";
  if (path.startsWith("/api/customer/") && !["GET", "HEAD"].includes(method)) {
    const token = csrf();
    if (token) headers["X-CSRF-Token"] = token;
  }
  let response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      method, credentials: "include", headers,
      ...(data !== undefined ? { body: JSON.stringify(data) } : {}),
    });
  } catch { throw new Error("Cannot reach the Meadi Store server."); }
  if (!response.ok) {
    const payload = await response.json().catch(() => null);
    const fields = payload?.detail?.json || {};
    const validation = Object.entries(fields).flatMap(([name, messages]) =>
      Array.isArray(messages) ? messages.map((message) => `${name}: ${message}`) : []);
    const error = new Error(validation.join(" ") || (typeof payload?.detail === "string" ? payload.detail : `Request failed (${response.status}).`));
    error.status = response.status;
    error.fields = fields;
    throw error;
  }
  return response.status === 204 ? null : response.json();
}

export const registerCustomer = (data) => request("/api/auth/register", "POST", data);
export const requestVerification = (email) => request("/api/auth/verify-email/request", "POST", { email });
export const confirmVerification = (email, code) => request("/api/auth/verify-email/confirm", "POST", { email, code });
export const requestPasswordReset = (email) => request("/api/auth/password-reset/request", "POST", { email });
export const confirmPasswordReset = (data) => request("/api/auth/password-reset/confirm", "POST", data);
export const getCustomerProfile = () => request("/api/customer/me");
export const updateCustomerProfile = (data) => request("/api/customer/me", "PATCH", data);
export const changeCustomerPassword = (current_password, new_password) => request("/api/customer/me/password", "POST", { current_password, new_password });
export const getCustomerAddresses = () => request("/api/customer/me/addresses");
export const addCustomerAddress = (data) => request("/api/customer/me/addresses", "POST", data);
export const updateCustomerAddress = (id, data) => request(`/api/customer/me/addresses/${encodeURIComponent(id)}`, "PATCH", data);
export const deleteCustomerAddress = (id) => request(`/api/customer/me/addresses/${encodeURIComponent(id)}`, "DELETE");
export const getCheckoutOptions = (currency) => request(`/api/customer/checkout/options?${new URLSearchParams({ currency })}`);
export const placeCustomerOrder = (data) => request("/api/customer/orders", "POST", data);
export const listCustomerOrders = () => request("/api/customer/orders");
export const getCustomerOrder = (orderNumber) => request(`/api/customer/orders/${encodeURIComponent(orderNumber)}`);
export const getCustomerOrderTracking = (orderNumber) => request(`/api/customer/orders/${encodeURIComponent(orderNumber)}/tracking`);
export const cancelCustomerOrder = (orderNumber) => request(`/api/customer/orders/${encodeURIComponent(orderNumber)}/cancel`, "POST", {});
export { loginRequest, logoutRequest };
