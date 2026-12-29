const defaultBase = import.meta.env?.PROD ? window.location.origin : "http://localhost:8000";
export const API_BASE_URL = (import.meta.env?.VITE_API_BASE_URL || defaultBase).replace(/\/+$/, "");

export function coverImageUrl(value) {
  if (!value) return null;
  try {
    const url = new URL(value, API_BASE_URL + "/");
    return ["http:", "https:"].includes(url.protocol) && !url.username && !url.password ? url.href : null;
  } catch {
    return null;
  }
}
