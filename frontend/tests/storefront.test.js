import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import test from "node:test";
import { createStoreConfig } from "../src/features/storefront/storeConfig.js";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { createServer } from "vite";
import { getPublicBook, getPublicBooks } from "../src/services/bookService.js";
import { categoriesFromBooks, filterPublicBooks, pageOf } from "../src/features/storefront/catalogData.js";
import { translations } from "../src/features/storefront/translations.js";

const books = [
  { id: 1, slug: "stories", title_en: "Stories from Home", title_ti: "ዛንታታት ካብ ገዛ", author_en: "Selam", author_ti: "ሰላም", description_en: "Home stories", description_ti: "ታሪኽ።", category: "Fiction", book_format: "physical", price_ugx: "20000.00", price_usd: "6.50", stock_quantity: 3, is_active: true, cover_image_url: "/api/book-covers/1", pages: 120 },
  { id: 2, slug: "poems", title_en: "Poems", title_ti: "ግጥሚ", author_en: "Ada", author_ti: "ኣዳ", description_en: "Poetry", description_ti: "ግጥሚ።", category: "Poetry", book_format: "ebook", price_ugx: "10000.00", price_usd: "3.00", stock_quantity: 0, is_active: true, cover_image_url: null, pages: null },
  { id: 3, slug: "hidden", title_en: "Hidden Book", title_ti: "ሓዲሽ መጽሓፍ", author_en: "Selam", author_ti: "ሰላም", description_en: "Hidden", description_ti: "ታሪኽ።", category: "Fiction", book_format: "physical", price_ugx: "5000.00", price_usd: "1.00", stock_quantity: 1, is_active: false, cover_image_url: null, pages: 50 },
];

test("public book API uses the real catalog and slug endpoints without credentials", async (t) => {
  const calls = t.mock.method(globalThis, "fetch", async () => Response.json(books.slice(0, 2)));
  assert.equal((await getPublicBooks()).length, 2);
  calls.mock.mockImplementation(async () => Response.json(books[0]));
  assert.equal((await getPublicBook("stories")).title_ti, books[0].title_ti);
  assert.equal(new URL(calls.mock.calls[0].arguments[0]).pathname, "/api/books");
  assert.equal(new URL(calls.mock.calls[1].arguments[0]).pathname, "/api/books/stories");
  assert.ok(calls.mock.calls.every((call) => call.arguments[1].credentials === "omit"));
  calls.mock.mockImplementation(async () => Response.json({ detail: "Book not found" }, { status: 404 }));
  await assert.rejects(getPublicBook("missing"), (error) => error.status === 404);
  calls.mock.mockImplementation(async () => { throw new TypeError("offline"); });
  await assert.rejects(getPublicBooks(), /Cannot reach the Meadi Store server/);
  assert.equal(calls.mock.callCount(), 4);
});

test("catalog search, category, format, sorting, pagination and featured subset use active books", () => {
  assert.deepEqual(categoriesFromBooks(books), [{ name: "Fiction", count: 1 }, { name: "Poetry", count: 1 }]);
  assert.deepEqual(filterPublicBooks(books, { search: "ግጥሚ" }).map((book) => book.id), [2]);
  assert.deepEqual(filterPublicBooks(books, { search: "SELAM" }).map((book) => book.id), [1]);
  assert.deepEqual(filterPublicBooks(books, { category: "Poetry", format: "ebook" }).map((book) => book.id), [2]);
  assert.deepEqual(filterPublicBooks(books, { category: "Poetry", format: "physical" }), []);
  assert.deepEqual(filterPublicBooks(books, { sort: "price_asc" }).map((book) => book.id), [2, 1]);
  assert.deepEqual(filterPublicBooks(books, { sort: "price_desc" }).map((book) => book.id), [1, 2]);
  assert.deepEqual(pageOf(filterPublicBooks(books), 2, 1).items.map((book) => book.id), [1]);
  assert.equal(pageOf(books.slice(0, 2), 99, 1).page, 2);
});

test("translations are centralized and the user-supplied draft remains marked for review", async () => {
  for (const entries of Object.values(translations)) for (const value of Object.values(entries)) {
    assert.equal(typeof value.en, "string");
    assert.ok(value.en.length > 0);
    assert.ok(value.ti === null || (typeof value.ti === "string" && value.ti.trim().length > 0));
  }
  const checklist = await readFile(new URL("../TRANSLATION_CHECKLIST.md", import.meta.url), "utf8");
  for (const [section, entries] of Object.entries(translations)) {
    assert.ok(checklist.includes(`## ${section}`));
    for (const [key, value] of Object.entries(entries)) {
      assert.ok(checklist.includes(`| \`${key}\` |`));
      if (value.ti === null) assert.ok(checklist.includes(`| \`${key}\` | ${value.en} | — | Missing from draft |`));
      else assert.ok(checklist.includes(`| \`${key}\` | ${value.en} | ${value.ti} | Needs review |`));
    }
  }
  assert.match(checklist, /Dynamic catalog content/);
});

test("contact destinations are configured only, safely normalized, and absent values stay unpublished", () => {
  const empty = createStoreConfig({});
  assert.equal(empty.contact.email, null);
  assert.equal(empty.contact.whatsapp, null);
  assert.deepEqual(empty.social, []);
  const configured = createStoreConfig({
    VITE_STORE_CONTACT_EMAIL: " support@example.org ",
    VITE_STORE_WHATSAPP_NUMBER: "+256 700 123 456",
    VITE_STORE_INSTAGRAM_URL: "https://instagram.com/meadi",
    VITE_STORE_FACEBOOK_URL: "javascript:alert(1)",
    VITE_STORE_TELEGRAM_URL: "https://t.me/meadi",
  });
  assert.equal(configured.contact.email, "support@example.org");
  assert.equal(configured.contact.whatsapp, "https://wa.me/256700123456");
  assert.deepEqual(configured.social, [["instagram", "https://instagram.com/meadi"], ["telegram", "https://t.me/meadi"]]);
});

test("homepage, catalog, details, bilingual hierarchy and route isolation render", async (t) => {
  const root = fileURLToPath(new URL("..", import.meta.url));
  const vite = await createServer({ root, server: { middlewareMode: true }, appType: "custom", logLevel: "silent" });
  t.after(async () => { await vite.close(); });
  const [layout, home, catalog, detail, categories, bilingual, app, auth, header, customerContext] = await Promise.all([
    vite.ssrLoadModule("/src/features/storefront/StorefrontLayout.jsx"),
    vite.ssrLoadModule("/src/features/storefront/Storefront.jsx"),
    vite.ssrLoadModule("/src/features/storefront/BookCatalog.jsx"),
    vite.ssrLoadModule("/src/features/storefront/BookDetails.jsx"),
    vite.ssrLoadModule("/src/features/storefront/Categories.jsx"),
    vite.ssrLoadModule("/src/features/storefront/BilingualText.jsx"),
    vite.ssrLoadModule("/src/App.jsx"),
    vite.ssrLoadModule("/src/context/AuthContext.jsx"),
    vite.ssrLoadModule("/src/features/storefront/StoreHeader.jsx"),
    vite.ssrLoadModule("/src/features/storefront/CustomerContext.jsx"),
  ]);
  const route = (path, element, routePath = path.split("?")[0]) => renderToStaticMarkup(React.createElement(MemoryRouter, { initialEntries: [path] },
    React.createElement(Routes, null, React.createElement(Route, { path: routePath, element }))));
  const homepage = route("/", React.createElement(home.default, { initialBooks: books }));
  assert.match(homepage, /storefront-hero\.png/);
  assert.ok(homepage.indexOf(translations.home.headline.ti) < homepage.indexOf(translations.home.headline.en));
  assert.match(homepage, /Wide Book Selection/);
  assert.match(homepage, /Payment Options/);
  assert.match(homepage, /Delivery Services/);
  assert.match(homepage, /Customer Support/);
  assert.match(homepage, /ዛንታታት ካብ ገዛ/);
  assert.match(homepage, /Stories from Home/);
  assert.doesNotMatch(homepage, /Hidden Book/);
  assert.match(homepage, /name="email"|type="email"/);
  assert.match(homepage, /type="checkbox"/);
  assert.match(route("/", React.createElement(home.default, { initialBooks: [] })), /Books will appear here/);
  assert.match(route("/", React.createElement(home.default)), /Loading books/);
  assert.match(route("/", React.createElement(home.FeaturedBooks, { books: null, loading: false, error: true, retry: () => {} })), /Books could not be loaded/);

  const catalogPage = route("/books?search=ግጥሚ&format=ebook", React.createElement(catalog.default, { initialBooks: books }), "/books");
  assert.match(catalogPage, /ግጥሚ/);
  assert.doesNotMatch(catalogPage, /Stories from Home/);
  assert.match(catalogPage, /href="\/books\/poems"/);
  assert.match(route("/books?search=missing", React.createElement(catalog.default, { initialBooks: books }), "/books"), /No books match these filters/);
  const details = route("/books/stories", React.createElement(detail.default, { initialBook: books[0] }), "/books/:slug");
  assert.match(details, /ዛንታታት ካብ ገዛ/);
  assert.match(details, /Home stories/);
  assert.match(details, /UGX 20,000/);
  assert.match(details, /USD 6\.50/);
  assert.match(route("/books/stories", React.createElement(detail.default), "/books/:slug"), /Loading book details/);
  assert.match(route("/categories", React.createElement(categories.default, { initialBooks: books })), /Fiction/);

  const dual = renderToStaticMarkup(React.createElement(bilingual.default, { ti: books[0].title_ti, en: books[0].title_en }));
  const navigationCopy = renderToStaticMarkup(React.createElement(bilingual.BilingualCopy, { section: "navigation", id: "home" }));
  assert.ok(navigationCopy.indexOf(translations.navigation.home.ti) < navigationCopy.indexOf(translations.navigation.home.en));
  assert.ok(dual.indexOf(books[0].title_ti) < dual.indexOf(books[0].title_en));
  assert.match(dual, /class="store-bilingual-ti" lang="ti"/);
  assert.match(dual, /class="store-bilingual-en" lang="en"/);
  const css = await readFile(new URL("../src/features/storefront/Storefront.css", import.meta.url), "utf8");
  assert.match(css, /\.store-bilingual-ti \{[^}]*font-size: 1\.16em/);
  assert.match(css, /\.store-bilingual-en \{[^}]*font-size: \.79em/);
  assert.match(css, /Noto Sans Ethiopic/);

  const customerHeader = (value) => renderToStaticMarkup(React.createElement(customerContext.CustomerContext.Provider, { value },
    React.createElement(MemoryRouter, null, React.createElement(header.default))));
  const guestHeader = customerHeader({ customer: null, checking: false, logout: async () => {} });
  assert.match(guestHeader, /Log in/);
  assert.match(guestHeader, /Register/);
  const signedInHeader = customerHeader({ customer: { first_name: "Example", last_name: "Reader", email: "reader@example.org" }, checking: false, logout: async () => {} });
  assert.match(signedInHeader, /Example Reader/);
  assert.match(signedInHeader, /My account/);
  assert.match(signedInHeader, /Log out/);

  const sharedRoute = React.createElement(Route, { path: "/", element: React.createElement(layout.default) },
    React.createElement(Route, { index: true, element: React.createElement(home.default, { initialBooks: [] }) }));
  const shared = renderToStaticMarkup(React.createElement(MemoryRouter, { initialEntries: ["/"] },
    React.createElement(Routes, null, sharedRoute)));
  for (const link of ["/", "/books", "/categories", "/about", "/contact", "/faq", "/account", "/cart", "/privacy", "/terms"]) assert.ok(shared.includes(`href="${link}"`));
  assert.match(shared, /aria-expanded="false"/);
  assert.match(shared, /aria-label="ድለዩ \/ Search"/);
  assert.doesNotMatch(shared, /mailto:/);
  assert.doesNotMatch(shared, /Subscription successful/i);

  const publicRoute = renderToStaticMarkup(React.createElement(auth.AuthProvider, null,
    React.createElement(MemoryRouter, { initialEntries: ["/"] }, React.createElement(app.AppRoutes))));
  const adminRoute = renderToStaticMarkup(React.createElement(auth.AuthProvider, null,
    React.createElement(MemoryRouter, { initialEntries: ["/adminmeadi"] }, React.createElement(app.AppRoutes))));
  assert.match(publicRoute, /Meadi Store/);
  assert.doesNotMatch(publicRoute, /admin-sidebar/);
  assert.match(adminRoute, /Checking your session/);
  assert.doesNotMatch(adminRoute, /store-header/);
});
