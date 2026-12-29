const defaults = {
  slug: "", category: "", book_format: "physical", pages: "", cover_image_url: "",
  title_en: "", author_en: "", description_en: "",
  title_ti: "", author_ti: "", description_ti: "",
  price_ugx: "", price_usd: "", stock_quantity: "0", is_active: true,
};

const textLimits = { slug: 191, category: 100, cover_image_url: 2048,
  title_en: 255, title_ti: 255, author_en: 255, author_ti: 255 };
const slugPattern = /^[\p{Alphabetic}\p{Mark}\p{Decimal_Number}\p{Connector_Punctuation}\u200c\u200d-]+$/u;

export function initialBookValues(book) {
  if (!book) return { ...defaults };
  const values = {};
  for (const key of Object.keys(defaults)) {
    values[key] = key === "is_active" ? book.is_active : String(book[key] ?? "");
  }
  return values;
}

function fieldError(name, value) {
  if (name === "is_active") return typeof value === "boolean" ? "" : "Choose an active status.";
  if (!value.trim()) {
    return name === "pages" || name === "cover_image_url" ? "" : "This field is required.";
  }
  if (textLimits[name] && [...value].length > textLimits[name]) {
    return "Use at most " + textLimits[name] + " characters.";
  }
  if (name === "slug" && !slugPattern.test(value)) return "Use letters, numbers, underscores or hyphens.";
  if (name === "book_format" && !["physical", "ebook"].includes(value)) return "Choose a valid format.";
  if (name.startsWith("description_") && new TextEncoder().encode(value).length > 65535) {
    return "The description exceeds 65,535 UTF-8 bytes.";
  }
  if (name === "pages" || name === "stock_quantity") {
    const min = name === "pages" ? 1 : 0;
    if (!/^\d+$/.test(value) || Number(value) < min || Number(value) > 2147483647) {
      return "Enter a whole number from " + min + " to 2,147,483,647.";
    }
  }
  if (name.startsWith("price_") && !/^(?:0*\d{1,10}(?:\.\d{0,2}0*)?|\.\d{1,2}0*)$/.test(value)) {
    return "Enter a nonnegative price up to 9,999,999,999.99 with at most two decimal places.";
  }
  return "";
}

export function prepareBookPayload(values, book = null) {
  const original = initialBookValues(book);
  const payload = {};
  const errors = {};
  for (const name of Object.keys(defaults)) {
    const value = values[name];
    if (book && value === original[name]) continue;
    const error = fieldError(name, value);
    if (error) {
      errors[name] = error;
      continue;
    }
    if (book && name.startsWith("price_") && Number(original[name]) === Number(value)) continue;
    let normalized = value;
    if (name === "pages" || name === "stock_quantity") {
      normalized = value.trim() ? Number(value) : null;
    } else if (name === "cover_image_url" && !value.trim()) {
      normalized = null;
    }
    if (!book || normalized !== book[name]) payload[name] = normalized;
  }
  return { payload, errors };
}
