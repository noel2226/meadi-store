import assert from "node:assert/strict";
import { fileURLToPath } from "node:url";
import test from "node:test";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { createServer } from "vite";
import { translations } from "../src/features/storefront/translations.js";
import { subscribeNewsletter, confirmNewsletter, unsubscribeNewsletter } from "../src/services/newsletterService.js";
import { exportNewsletterSubscribers, getNewsletterSubscriber, listNewsletterSubscribers } from "../src/services/newsletterAdminService.js";

test("newsletter form renders email and explicit consent with Tigrinya before English", async () => {
  const root = fileURLToPath(new URL("..", import.meta.url));
  const vite = await createServer({ root, server: { middlewareMode: true }, appType: "custom", logLevel: "silent" });
  try {
    const { default: Form } = await vite.ssrLoadModule("/src/features/storefront/NewsletterSection.jsx");
    const html = renderToStaticMarkup(React.createElement(Form));
    assert.match(html, /type="email"/);
    assert.match(html, /type="checkbox"/);
    assert.match(html, /disabled=""/);
    assert.ok(translations.newsletter.consent.ti);
    assert.ok(translations.newsletter.confirmSuccess.ti);
    assert.ok(html.includes(translations.newsletter.consent.ti));
    assert.ok(html.indexOf(translations.newsletter.consent.ti) < html.indexOf(translations.newsletter.consent.en));
  } finally { await vite.close(); }
});

test("newsletter API submits consent, confirms and unsubscribes using anonymous requests", async (t) => {
  const calls = t.mock.method(globalThis, "fetch", async (_url, options) => {
    assert.equal(options.credentials, "omit");
    return Response.json({ message: "If eligible, a confirmation email will be sent." });
  });
  await subscribeNewsletter({ email: "reader@example.org", consent: true });
  assert.deepEqual(JSON.parse(calls.mock.calls[0].arguments[1].body), { email: "reader@example.org", consent: true });
  calls.mock.mockImplementation(async () => Response.json({ status: "subscribed" }));
  assert.equal((await confirmNewsletter("secret-token")).status, "subscribed");
  assert.match(calls.mock.calls[1].arguments[0], /newsletter\/confirm\?token=secret-token/);
  calls.mock.mockImplementation(async () => Response.json({ status: "unsubscribed" }));
  assert.equal((await unsubscribeNewsletter("secret-token")).status, "unsubscribed");
  assert.equal(JSON.parse(calls.mock.calls[2].arguments[1].body).token, "secret-token");
});

test("newsletter API exposes a useful failure instead of reporting success", async (t) => {
  t.mock.method(globalThis, "fetch", async () => Response.json({ detail: "Newsletter confirmation is temporarily unavailable." }, { status: 503 }));
  await assert.rejects(subscribeNewsletter({ email: "reader@example.org", consent: true }),
    (error) => error.status === 503 && /temporarily unavailable/.test(error.message));
});

test("admin subscriber list, details and CSV use credentialed endpoints", async (t) => {
  const calls = t.mock.method(globalThis, "fetch", async (url, options) => {
    assert.equal(options.credentials, "include");
    if (String(url).endsWith("/export")) return new Response("email\\nreader@example.org\\n", { headers: { "Content-Type": "text/csv" } });
    return Response.json({ items: [], total: 0, page: 1, per_page: 20, stats: { total: 0, subscribed: 0, pending: 0, unsubscribed: 0 } });
  });
  await listNewsletterSubscribers({ search: "reader", status: "subscribed", page: 2 });
  await getNewsletterSubscriber(7);
  assert.match(calls.mock.calls[0].arguments[0], /search=reader/);
  assert.match(calls.mock.calls[0].arguments[0], /status=subscribed/);
  assert.match(calls.mock.calls[1].arguments[0], /subscribers\/7$/);
  assert.match(await (await exportNewsletterSubscribers()).text(), /reader@example.org/);
});
