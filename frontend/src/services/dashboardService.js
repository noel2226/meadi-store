import { API_BASE_URL } from "./apiBase.js";

async function request(path) {
  let response;
  try { response = await fetch(`${API_BASE_URL}${path}`, { credentials: "include" }); }
  catch { throw new Error("Cannot reach the Meadi Store server. Check your connection and try again."); }
  if (!response.ok) {
    const payload = await response.json().catch(() => null);
    const error = new Error(typeof payload?.detail === "string" ? payload.detail : `Request failed (${response.status}).`);
    error.status = response.status;
    throw error;
  }
  return response.json();
}

export function getDashboardSummary(days = 7) {
  return request(`/api/admin/dashboard/summary?${new URLSearchParams({ days: String(days) })}`);
}

export const getAdminIdentity = () => request("/api/admin/dashboard/me");
