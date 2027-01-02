import { API_BASE_URL } from "./apiBase.js";

async function request(path) {
  let response;
  try { response = await fetch(`${API_BASE_URL}${path}`, { credentials: "include" }); }
  catch { throw new Error("Cannot reach the Meadi Store server. Check your connection and try again."); }
  if (!response.ok) {
    const payload = await response.json().catch(() => null);
    throw new Error(typeof payload?.detail === "string" ? payload.detail : `Request failed (${response.status}).`);
  }
  return response;
}

export async function listNewsletterSubscribers({ search = "", status = "", page = 1, perPage = 20 } = {}) {
  const query = new URLSearchParams({ page: String(page), per_page: String(perPage) });
  if (search) query.set("search", search);
  if (status) query.set("status", status);
  return (await request(`/api/admin/newsletter/subscribers?${query}`)).json();
}

export async function getNewsletterSubscriber(id) {
  return (await request(`/api/admin/newsletter/subscribers/${encodeURIComponent(id)}`)).json();
}

export async function exportNewsletterSubscribers() {
  return (await request("/api/admin/newsletter/subscribers/export")).blob();
}
