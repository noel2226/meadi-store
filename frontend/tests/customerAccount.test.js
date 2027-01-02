import assert from "node:assert/strict";
import test from "node:test";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { createServer } from "vite";
import { readFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import * as account from "../src/services/customerAccountService.js";
import { translations } from "../src/features/storefront/translations.js";
import { isValidCustomerPassword } from "../src/features/storefront/passwordPolicy.js";

test("customer password validation accepts 8 through 128 characters", () => {
  for (const [length, accepted] of [[7, false], [8, true], [128, true], [129, false]]) {
    assert.equal(isValidCustomerPassword("x".repeat(length)), accepted);
    assert.equal(isValidCustomerPassword("🔐".repeat(length)), accepted);
  }
  assert.equal(isValidCustomerPassword(""), false);
  assert.match(translations.customer.passwordPolicy.en, /at least 8 characters/);
  assert.match(translations.customer.weakPassword.en, /between 8 and 128/);
  assert.ok(translations.customer.passwordPolicy.ti.includes("8"));
  assert.ok(translations.customer.weakPassword.ti.includes("8ን 128ን"));
});

test("customer requests use cookies, CSRF and owned URLs without exposing session tokens", async (t) => {
  const old = Object.getOwnPropertyDescriptor(globalThis, "document");
  Object.defineProperty(globalThis, "document", { configurable: true, value: { cookie: "meadi_csrf=token%2Fvalue" } });
  t.after(() => { if (old) Object.defineProperty(globalThis, "document", old); else delete globalThis.document; });
  const calls = t.mock.method(globalThis, "fetch", async () => Response.json({ id: 7, addresses: [] }));
  await account.getCustomerProfile();
  await account.updateCustomerProfile({ first_name: "Reader" });
  await account.addCustomerAddress({ city: "Kampala" });
  await account.updateCustomerAddress(9, { is_default_shipping: true });
  calls.mock.mockImplementation(async () => new Response(null, { status: 204 }));
  await account.deleteCustomerAddress(9);
  const paths = calls.mock.calls.map((call) => new URL(call.arguments[0]).pathname);
  assert.deepEqual(paths, ["/api/customer/me", "/api/customer/me", "/api/customer/me/addresses", "/api/customer/me/addresses/9", "/api/customer/me/addresses/9"]);
  assert.ok(calls.mock.calls.every((call) => call.arguments[1].credentials === "include"));
  assert.ok(calls.mock.calls.slice(1).every((call) => call.arguments[1].headers["X-CSRF-Token"] === "token/value"));
  const source = await readFile(new URL("../src/features/storefront/CustomerContext.jsx", import.meta.url), "utf8");
  assert.doesNotMatch(source, /localStorage|sessionStorage/);
});

test("registration, verification and recovery use existing backend contracts", async (t) => {
  const old = Object.getOwnPropertyDescriptor(globalThis, "document");
  Object.defineProperty(globalThis, "document", { configurable: true, value: { cookie: "" } });
  t.after(() => { if (old) Object.defineProperty(globalThis, "document", old); else delete globalThis.document; });
  const calls = t.mock.method(globalThis, "fetch", async () => Response.json({ verification_available: true }, { status: 202 }));
  await account.registerCustomer({ first_name: "Reader", last_name: "Example", email: "reader@example.org", phone: "+256700123456", password: "long password phrase" });
  await account.requestVerification("reader@example.org");
  calls.mock.mockImplementation(async () => new Response(null, { status: 204 }));
  await account.confirmVerification("reader@example.org", "code");
  calls.mock.mockImplementation(async () => Response.json({ message: "Queued" }, { status: 202 }));
  await account.requestPasswordReset("reader@example.org");
  calls.mock.mockImplementation(async () => new Response(null, { status: 204 }));
  await account.confirmPasswordReset({ email: "reader@example.org", code: "code", new_password: "long replacement phrase" });
  assert.deepEqual(calls.mock.calls.map((call) => new URL(call.arguments[0]).pathname), [
    "/api/auth/register", "/api/auth/verify-email/request", "/api/auth/verify-email/confirm",
    "/api/auth/password-reset/request", "/api/auth/password-reset/confirm",
  ]);
  assert.ok(calls.mock.calls.every((call) => call.arguments[1].credentials === "include"));
  assert.ok(calls.mock.calls.every((call) => !("X-CSRF-Token" in call.arguments[1].headers)));
});

test("registration, login, verification, recovery, profile and addresses render", async (t) => {
  const root = fileURLToPath(new URL("..", import.meta.url));
  const vite = await createServer({ root, server: { middlewareMode: true }, appType: "custom", logLevel: "silent" });
  t.after(async () => { await vite.close(); });
  const [auth, accountPage, context, app] = await Promise.all([
    vite.ssrLoadModule("/src/features/storefront/CustomerAuth.jsx"),
    vite.ssrLoadModule("/src/features/storefront/CustomerAccount.jsx"),
    vite.ssrLoadModule("/src/features/storefront/CustomerContext.jsx"),
    vite.ssrLoadModule("/src/App.jsx"),
  ]);
  const sample = { id: 7, first_name: "Reader", last_name: "Example", email: "reader@example.org", phone: null,
    status: "active", addresses: [{ id: 3, recipient_name: "Reader", city: "Kampala", region: "Central", country: "Uganda", street_address: "Main Street", phone: "+256700123456", is_default_shipping: true, is_default_billing: false }] };
  const render = (element, path, customer = null) => renderToStaticMarkup(React.createElement(MemoryRouter, { initialEntries: [path] },
    React.createElement(context.CustomerContext.Provider, { value: { customer, checking: false, login: async () => {}, logout: async () => {}, refresh: () => {}, clear: () => {} } }, element)));
  const registration = render(React.createElement(auth.default, { mode: "register" }), "/register");
  for (const name of ["first_name", "last_name", "email", "phone", "password", "confirm_password"]) assert.ok(registration.includes(`name="${name}"`));
  assert.match(registration, /Show password/);
  assert.match(render(React.createElement(auth.default, { mode: "login" }), "/login"), /Forgot password/);
  assert.match(render(React.createElement(auth.default, { mode: "verify" }), "/verify-email"), /Verification code/);
  assert.match(render(React.createElement(auth.default, { mode: "forgot" }), "/forgot-password"), /Request reset code/);
  assert.match(render(React.createElement(auth.default, { mode: "reset" }), "/reset-password"), /Confirm password/);
  assert.match(render(React.createElement(accountPage.default, { mode: "profile" }), "/account/profile", sample), /Change password/);
  assert.match(render(React.createElement(accountPage.default, { mode: "addresses" }), "/account/addresses", sample), /Main Street/);
  assert.ok(typeof app.AppRoutes === "function");
  for (const key of ["login", "register", "verify", "forgot", "reset", "profile", "addresses", "address_type", "passwordChanged"]) {
    assert.ok(translations.customer[key].ti);
    assert.ok(translations.customer[key].en);
  }
  const source = await readFile(new URL("../src/App.jsx", import.meta.url), "utf8");
  for (const path of ["/login", "/register", "/verify-email", "/forgot-password", "/reset-password", "/account", "/account/profile", "/account/addresses"]) assert.ok(source.includes(`path="${path}"`));
});
