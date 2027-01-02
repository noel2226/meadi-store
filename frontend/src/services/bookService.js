import { API_BASE_URL } from "./apiBase.js";

function readCsrfToken() {
  const prefix = "meadi_csrf=";
  const cookie = document.cookie.split(";").map((part) => part.trim())
    .find((part) => part.startsWith(prefix));
  if (!cookie) return null;
  try {
    return decodeURIComponent(cookie.slice(prefix.length));
  } catch {
    return null;
  }
}

function responseError(status, detail) {
  const fields = {};
  for (const [name, messages] of Object.entries(detail?.json ?? {})) {
    if (Array.isArray(messages)) fields[name] = messages.join(" ");
  }
  const validation = Object.entries(fields)
    .map(([name, message]) => `${name.replaceAll("_", " ")}: ${message}`)
    .join(" ");
  const message = typeof detail === "string" ? detail : validation;
  const error = new Error(message || `The request failed with status ${status}.`);
  error.fields = fields;
  error.status = status;
  return error;
}

async function bookRequest(path, method = "GET", data) {
  const publicRead = method === "GET" && (path === "/api/books" || path.startsWith("/api/books/"));
  const options = { method, credentials: publicRead ? "omit" : "include" };
  if (method !== "GET") {
    const csrfToken = readCsrfToken();
    options.headers = {};
    if (csrfToken) options.headers["X-CSRF-Token"] = csrfToken;
    if (data instanceof FormData) {
      options.body = data;
    } else if (data !== undefined) {
      options.headers["Content-Type"] = "application/json";
      options.body = JSON.stringify(data);
    }
  }

  let response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, options);
  } catch {
    throw new Error(
      "Cannot reach the Meadi Store server. Check your connection and try again.",
    );
  }

  if (!response.ok) {
    const payload = await response.json().catch(() => null);
    throw responseError(response.status, payload?.detail);
  }

  if (response.status !== 204) return response.json();
}

export function getAdminBooks() {
  return bookRequest("/api/admin/books");
}

export function getPublicBooks() {
  return bookRequest("/api/books");
}

export function getPublicBook(slug) {
  return bookRequest(`/api/books/${encodeURIComponent(slug)}`);
}

export function uploadBookCover(file) {
  const data = new FormData();
  data.append("file", file);
  return bookRequest("/api/uploads/book-covers", "POST", data);
}

export function createBook(book) {
  return bookRequest("/api/books", "POST", book);
}

export function updateBook(id, changes) {
  return bookRequest(`/api/books/${encodeURIComponent(id)}`, "PATCH", changes);
}

export function deleteBook(id) {
  return bookRequest(`/api/books/${encodeURIComponent(id)}`, "DELETE");
}
