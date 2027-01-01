import { API_BASE_URL } from "./apiBase.js";
const CSRF_COOKIE_NAME = "meadi_csrf";
const CSRF_METHODS = new Set(["POST", "PUT", "PATCH", "DELETE"]);

function readCsrfToken() {
  for (const entry of document.cookie.split(";")) {
    const part = entry.trim();
    if (!part.startsWith(`${CSRF_COOKIE_NAME}=`)) {
      continue;
    }
    const value = part.slice(CSRF_COOKIE_NAME.length + 1);
    if (!value) {
      return null;
    }
    try {
      return decodeURIComponent(value);
    } catch {
      return null;
    }
  }
  return null;
}

async function request(path, options = {}) {
  const { method = "GET", headers = {}, ...rest } = options;
  const requestOptions = {
    ...rest,
    method,
    credentials: "include",
    headers: { ...headers },
  };
  if (CSRF_METHODS.has(method.toUpperCase())) {
    const csrfToken = readCsrfToken();
    if (csrfToken !== null) {
      requestOptions.headers["X-CSRF-Token"] = csrfToken;
    }
  }
  let response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, requestOptions);
  } catch {
    throw new Error(
      "Cannot reach the Meadi Store server. Check your connection and try again.",
    );
  }
  if (!response.ok) {
    const payload = await response.json().catch(() => null);
    const message = payload && payload.detail
      ? payload.detail
      : `The request failed with status ${response.status}.`;
    throw new Error(message);
  }
  return response;
}

export async function login(email, password) {
  await request("/api/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password }),
  });
}

export async function logout() {
  await request("/api/auth/logout", { method: "POST" });
}

export async function sessionStatus() {
  let response;
  try {
    response = await fetch(`${API_BASE_URL}/api/auth/session`, {
      method: "GET",
      credentials: "include",
    });
  } catch {
    // A network failure is never proof of an authenticated session.
    return false;
  }
  if (response.status === 204) {
    return true;
  }
  if (response.status === 401 || response.status === 403) {
    return false;
  }
  throw new Error(`The session check failed with status ${response.status}.`);
}
