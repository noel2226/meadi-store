export const navigation = [
  { heading: "Main", items: [{ label: "Overview", path: "/adminmeadi" }] },
  { heading: "Catalog", items: [{ label: "Books", path: "/adminmeadi/books" }, { label: "Inventory", path: "/adminmeadi/inventory" }] },
  { heading: "Customers", items: [{ label: "Customers", path: "/adminmeadi/customers" }] },
  { heading: "Audience", items: [{ label: "Newsletter subscribers", path: "/adminmeadi/newsletter" }] },
  { heading: "Sales", items: [{ label: "Orders", path: "/adminmeadi/orders" }, { label: "Payments", path: "/adminmeadi/payments" },
    { label: "Payment Methods", path: "/adminmeadi/payment-methods" }] },
  { heading: "Logistics", items: [{ label: "Deliveries", path: "/adminmeadi/deliveries" },
    { label: "Delivery Providers", path: "/adminmeadi/delivery-providers" }] },
];

export function currentAdminPage(pathname) {
  const path = pathname.replace(/\/$/, "") || "/adminmeadi";
  const items = navigation.flatMap((section) => section.items);
  const matches = items.filter((item) => path === item.path || path.startsWith(`${item.path}/`));
  const item = matches.sort((a, b) => b.path.length - a.path.length)[0] || items[0];
  const detail = path !== item.path;
  const title = path === "/adminmeadi/deliveries/new" ? "Create delivery"
    : detail ? `${item.label} details` : item.label;
  return { ...item, title, detail };
}

export function money(value, currency) {
  return `${currency} ${Number(value || 0).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

export function statusLabel(status) {
  return String(status).replaceAll("_", " ");
}

export function activityTrendMax(days, currency) {
  return Math.max(1, ...days.map((day) => Number(day.sales[currency] || 0)));
}
