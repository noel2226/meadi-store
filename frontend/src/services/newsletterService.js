import { API_BASE_URL } from "./apiBase.js";

async function request(path, options = {}) {
  let response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      credentials: "omit",
      headers: options.body ? { "Content-Type": "application/json" } : undefined,
      ...options,
    });
  } catch {
    throw new Error("Cannot reach the Meadi Store server. Please try again.");
  }
  const payload = await response.json().catch(() => null);
  if (!response.ok) {
    const error = new Error(typeof payload?.detail === "string" ? payload.detail : `Request failed (${response.status}).`);
    error.status = response.status;
    throw error;
  }
  return payload;
}

export const subscribeNewsletter = ({ email, consent }) => request("/api/newsletter/subscribe", {
  method: "POST", body: JSON.stringify({ email, consent }),
});

export const confirmNewsletter = (token) => request(`/api/newsletter/confirm?token=${encodeURIComponent(token)}`);

export const unsubscribeNewsletter = (token) => request("/api/newsletter/unsubscribe", {
  method: "POST", body: JSON.stringify({ token }),
});
