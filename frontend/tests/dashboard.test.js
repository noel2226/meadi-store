import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import test from "node:test";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { createServer } from "vite";
import { getAdminIdentity, getDashboardSummary } from "../src/services/dashboardService.js";
import { currentAdminPage, money, navigation } from "../src/features/admin/dashboardView.js";

test("dashboard API uses the authenticated session and propagates errors", async (t) => {
  const calls = t.mock.method(globalThis, "fetch", async () => Response.json({ books: { total: 2 } }));
  assert.equal((await getDashboardSummary(30)).books.total, 2);
  await getAdminIdentity();
  assert.equal(new URL(calls.mock.calls[0].arguments[0]).pathname, "/api/admin/dashboard/summary");
  assert.equal(new URL(calls.mock.calls[0].arguments[0]).searchParams.get("days"), "30");
  assert.equal(new URL(calls.mock.calls[1].arguments[0]).pathname, "/api/admin/dashboard/me");
  assert.ok(calls.mock.calls.every((call) => call.arguments[1].credentials === "include"));
  calls.mock.mockImplementation(async () => Response.json({ detail: "Administrator access required" }, { status: 403 }));
  await assert.rejects(getDashboardSummary(), (error) => error.status === 403 && /Administrator/.test(error.message));
  calls.mock.mockImplementation(async () => { throw new TypeError("offline"); });
  await assert.rejects(getAdminIdentity(), /Cannot reach the Meadi Store server/);
  assert.equal(calls.mock.callCount(), 4);
});

test("every management route is grouped and detail breadcrumbs resolve to the parent", () => {
  assert.deepEqual(navigation.map((group) => group.heading), ["Main", "Catalog", "Customers", "Audience", "Sales", "Logistics"]);
  assert.deepEqual(navigation.flatMap((group) => group.items.map((item) => item.path)), [
    "/adminmeadi", "/adminmeadi/books", "/adminmeadi/inventory", "/adminmeadi/customers", "/adminmeadi/newsletter",
    "/adminmeadi/orders", "/adminmeadi/payments", "/adminmeadi/payment-methods",
    "/adminmeadi/deliveries", "/adminmeadi/delivery-providers",
  ]);
  assert.equal(currentAdminPage("/adminmeadi/orders/12").path, "/adminmeadi/orders");
  assert.equal(currentAdminPage("/adminmeadi/payments/7").title, "Payments details");
  assert.equal(currentAdminPage("/adminmeadi/deliveries/new").path, "/adminmeadi/deliveries");
  assert.equal(money("1000.5", "UGX").startsWith("UGX "), true);
});

test("layout and overview render navigation, active state, real widgets, and empty/error states", async (t) => {
  const root = fileURLToPath(new URL("..", import.meta.url));
  const vite = await createServer({ root, server: { middlewareMode: true }, appType: "custom", logLevel: "silent" });
  t.after(async () => { await vite.close(); });
  const [{ default: AdminDashboard }, { default: Overview }, { AuthProvider }] = await Promise.all([
    vite.ssrLoadModule("/src/features/admin/AdminDashboard.jsx"),
    vite.ssrLoadModule("/src/features/admin/Overview.jsx"),
    vite.ssrLoadModule("/src/context/AuthContext.jsx"),
  ]);
  function shell(path) {
    return renderToStaticMarkup(React.createElement(AuthProvider, null,
      React.createElement(MemoryRouter, { initialEntries: [path] },
        React.createElement(Routes, null,
          React.createElement(Route, { path: "/adminmeadi", element: React.createElement(AdminDashboard) },
            React.createElement(Route, { path: "payments/:paymentId", element: React.createElement("p", null, "Payment detail content") }),
          ),
        ),
      ),
    ));
  }
  const html = shell("/adminmeadi/payments/7");
  assert.match(html, /Payment detail content/);
  assert.match(html, /aria-label="Primary"/);
  assert.match(html, /aria-label="Breadcrumb"/);
  assert.match(html, /aria-controls="admin-sidebar" aria-expanded="false"/);
  assert.match(html, /<a aria-current="page" class="admin-nav-item active" href="\/adminmeadi\/payments"[^>]*>Payments<\/a>/);
  assert.match(html, /Administrator/);
  for (const item of navigation.flatMap((section) => section.items)) assert.ok(html.includes(`href="${item.path}"`));
  const css = await readFile(new URL("../src/features/admin/AdminDashboard.css", import.meta.url), "utf8");
  assert.match(css, /@media \(max-width: 900px\)/);
  assert.match(css, /\.admin-sidebar-open/);

  const data = {
    period_start: "2026-12-24", period_end: "2026-12-30",
    books: { total: 2, active: 2, low_stock: 1, out_of_stock: 1 },
    customers: { total: 1 },
    orders: { total: 1, by_status: { pending: 1 } },
    payments: { total: 1, by_status: { paid: 1 } },
    deliveries: { total: 1, by_status: { pending: 1, preparing: 0, ready_for_pickup: 0 } },
    sales: { net_sales: { UGX: "10000.00", USD: "6.50" }, outstanding: { UGX: "5000.00", USD: "0.00" } },
    daily_trend: [{ date: "2026-12-30", sales: { UGX: "10000.00", USD: "6.50" }, orders: 1 }],
    recent_orders: [{ id: 1, order_number: "MEA-1", customer_name: "Selam", created_at: "2026-12-30T00:00:00Z", total_amount: "15000.00", currency: "UGX", status: "pending", payment_status: "paid" }],
    recent_payments: [{ id: 1, reference: "PAY-1", order_number: "MEA-1", customer_name: "Selam", method_name: "Bank", amount: "10000.00", currency: "UGX", status: "paid", updated_at: "2026-12-30T00:00:00Z" }],
    recent_deliveries: [{ id: 1, reference: "DEL-1", order_number: "MEA-1", provider_name: "Local", tracking_number: "TRACK-1", status: "pending" }],
    inventory_alerts: [{ book_id: 1, title_en: "Tigrinya book", stock_quantity: 0, low_stock_threshold: 5, status: "out_of_stock" }],
    recent_stock_updates: [],
    recent_activity: [{ kind: "order", title: "New order MEA-1", occurred_at: "2026-12-30T00:00:00Z", href: "/adminmeadi/orders/1" }],
  };
  const renderOverview = (props) => renderToStaticMarkup(React.createElement(MemoryRouter, null, React.createElement(Overview, props)));
  const content = renderOverview({ initialData: data });
  for (const label of ["Total books", "Total customers", "Total sales", "Outstanding payments", "Recent orders", "Recent payments", "Recent deliveries", "Inventory alerts", "Recent activity"]) assert.ok(content.includes(label));
  assert.match(content, /UGX 10,000\.00/);
  assert.match(content, /USD 6\.50/);
  assert.match(content, /MEA-1/);
  assert.match(content, /PAY-1/);
  assert.match(content, /DEL-1/);
  assert.match(content, /Tigrinya book/);
  assert.match(renderOverview({}), /Loading dashboard/);
  assert.match(renderOverview({ initialError: "Cannot reach server" }), /Cannot reach server/);
  const empty = renderOverview({ initialData: { ...data, recent_orders: [], recent_payments: [], recent_deliveries: [], inventory_alerts: [], recent_activity: [] } });
  assert.match(empty, /No orders yet/);
  assert.match(empty, /No payments yet/);
  assert.match(empty, /No deliveries yet/);
  assert.match(empty, /No activity in this period/);
});
