import { useEffect, useRef, useState } from "react";
import { coverImageUrl } from "../../services/apiBase.js";
import { uploadBookCover } from "../../services/bookService.js";
import { initialBookValues, prepareBookPayload } from "./bookFormData.js";

export default function BookForm({ book, busy, onSave, onCancel }) {
  const [values, setValues] = useState(() => initialBookValues(book));
  const [errors, setErrors] = useState({});
  const [message, setMessage] = useState("");
  const submitting = useRef(false);
  const fileInput = useRef(null);
  const [file, setFile] = useState(null);
  const [preview, setPreview] = useState(null);
  const [uploading, setUploading] = useState(false);
  const locked = busy || uploading;
  const invalidFile = file && (file.size === 0 || file.size > 5 * 1024 * 1024)
    ? "Choose a nonempty cover image up to 5 MB."
    : "";

  useEffect(() => {
    if (!file || invalidFile) {
      setPreview(null);
      return;
    }
    const url = URL.createObjectURL(file);
    setPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [file, invalidFile]);

  function discardSelection() {
    setFile(null);
    fileInput.current.value = "";
  }

  async function handleSubmit(event) {
    event.preventDefault();
    if (locked || submitting.current || invalidFile) return;
    const form = event.currentTarget;
    const result = prepareBookPayload(values, book);
    setErrors(result.errors);
    const firstInvalid = Object.keys(result.errors)[0];
    if (firstInvalid) {
      setMessage("Please check the highlighted fields.");
      form.elements.namedItem(firstInvalid)?.focus();
      return;
    }
    if (book && !file && Object.keys(result.payload).length === 0) {
      setMessage("Change a field before saving.");
      return;
    }
    submitting.current = true;
    setMessage("");
    try {
      if (file) {
        setUploading(true);
        const { url } = await uploadBookCover(file);
        result.payload.cover_image_url = url;
        // Reuse the stored image if the subsequent book request needs a retry.
        setValues((current) => ({ ...current, cover_image_url: url }));
        discardSelection();
        setUploading(false);
      }
      await onSave(result.payload);
    } catch (error) {
      setErrors(error.fields ?? {});
      setMessage(error.message || "Could not save this book.");
      form.elements.namedItem(Object.keys(error.fields ?? {})[0])?.focus();
    } finally {
      setUploading(false);
      submitting.current = false;
    }
  }

  function field(name, label, { as: Control = "input", children, ...options } = {}) {
    const id = "book-" + name;
    return (
      <div className="book-field">
        <label htmlFor={id}>{label}</label>
        <Control
          id={id}
          name={name}
          required
          {...options}
          value={values[name]}
          aria-invalid={Boolean(errors[name])}
          aria-describedby={errors[name] ? id + "-error" : undefined}
          onChange={(event) => {
            const value = event.target.value;
            setValues((current) => ({ ...current, [name]: value }));
            setErrors((current) => ({ ...current, [name]: undefined }));
          }}
        >{children}</Control>
        {errors[name] && <span className="book-error" id={id + "-error"}>{errors[name]}</span>}
      </div>
    );
  }

  return (
    <form className="book-form book-panel" noValidate onSubmit={handleSubmit}>
      <fieldset className="book-fields" disabled={locked}>
        <legend>Catalog details</legend>
        {field("slug", "Slug")}
        {field("category", "Category")}
        {field("book_format", "Format", {
          as: "select",
          children: <><option value="physical">Physical</option><option value="ebook">Ebook</option></>,
        })}
        {field("pages", "Pages (optional)", { inputMode: "numeric", required: false })}
        <div className="book-field">
          <label htmlFor="book-cover">Cover image (optional)</label>
          <input id="book-cover" name="cover_image_url" ref={fileInput} type="file"
            accept="image/jpeg,image/png,image/webp" aria-describedby="book-cover-help"
            onChange={(event) => { setFile(event.target.files[0] ?? null); setMessage(""); }} />
          <small id="book-cover-help">JPEG, PNG, or WebP, up to 5 MB.</small>
          {(invalidFile || errors.cover_image_url) && (
            <span role="alert" className="book-error">{invalidFile || errors.cover_image_url}</span>
          )}
          {(preview || coverImageUrl(values.cover_image_url)) && (
            <img className="book-cover-preview" src={preview || coverImageUrl(values.cover_image_url)}
              alt={preview ? "Selected cover preview" : "Current book cover"} />
          )}
          {file ? (
            <button type="button" onClick={discardSelection}>Discard selection</button>
          ) : values.cover_image_url && (
            <button type="button" onClick={() => setValues((current) => ({ ...current, cover_image_url: "" }))}>
              Remove cover
            </button>
          )}
        </div>
      </fieldset>
      {[["en", "English"], ["ti", "Tigrinya"]].map(([lang, label]) => (
        <fieldset key={lang} className="book-fields" disabled={locked}>
          <legend>{label}</legend>
          {field("title_" + lang, label + " title", { lang })}
          {field("author_" + lang, label + " author", { lang })}
          {field("description_" + lang, label + " description", { as: "textarea", rows: 4, lang })}
        </fieldset>
      ))}
      <fieldset className="book-fields" disabled={locked}>
        <legend>Pricing and inventory</legend>
        {field("price_ugx", "Price (UGX)", { inputMode: "decimal" })}
        {field("price_usd", "Price (USD)", { inputMode: "decimal" })}
        {field("stock_quantity", "Stock quantity", { inputMode: "numeric" })}
        <label>
          <input
            type="checkbox"
            name="is_active"
            checked={values.is_active}
            onChange={(event) => setValues({ ...values, is_active: event.target.checked })}
          /> Active in storefront
        </label>
        {errors.is_active && <span className="book-error">{errors.is_active}</span>}
      </fieldset>
      {message && <p className="book-error" role="alert">{message}</p>}
      <div className="book-actions">
        <button type="submit" className="book-button book-primary" disabled={locked || Boolean(invalidFile)}>
          {uploading ? "Uploading cover…" : busy ? "Saving…" : book ? "Save changes" : "Add book"}
        </button>
        <button type="button" className="book-button" disabled={locked} onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
}
