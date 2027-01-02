import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { createDeliveryProvider, deleteDeliveryProvider, listDeliveryProviders, updateDeliveryProvider } from "../../services/deliveryService.js";
import "./Orders.css";

const initial = { code: "", name: "", provider_type: "local", description: "", contact_phone: "", contact_email: "", website: "", display_order: 0, is_enabled: true, shipping_fee_ugx: "", shipping_fee_usd: "", instructions: "", service_area: "", estimated_days: "", tracking_url: "" };
const metadataFields = ["instructions", "service_area", "estimated_days", "tracking_url"];

function ProviderForm({ provider, busy, error, onSave, onCancel }) {
  const [form, setForm] = useState(() => ({ ...initial, ...provider, ...provider?.public_metadata }));
  const set = (key, value) => setForm((current) => ({ ...current, [key]: value }));
  function submit(event) {
    event.preventDefault();
    const public_metadata = Object.fromEntries(metadataFields.filter((key) => form[key]?.trim()).map((key) => [key, form[key].trim()]));
    const shared = { name: form.name.trim(), provider_type: form.provider_type, description: form.description.trim() || null,
      contact_phone: form.contact_phone.trim() || null, contact_email: form.contact_email.trim() || null,
      website: form.website.trim() || null, display_order: Number(form.display_order), is_enabled: form.is_enabled, public_metadata,
      shipping_fee_ugx: form.shipping_fee_ugx === "" ? null : form.shipping_fee_ugx,
      shipping_fee_usd: form.shipping_fee_usd === "" ? null : form.shipping_fee_usd };
    onSave(provider ? shared : { ...shared, code: form.code.trim() });
  }
  return <form className="order-card" onSubmit={submit}><h3>{provider ? `Edit ${provider.name}` : "Create provider"}</h3>
    <p>Providers are manually managed. Configure a fee in each currency you want customers to use. No carrier API is connected.</p>
    <div className="order-form-grid">
      {!provider && <label>Code<input required pattern="[a-z][a-z0-9_]{1,49}" maxLength="50" value={form.code} onChange={(event) => set("code", event.target.value)} /></label>}
      <label>Name<input required minLength="2" maxLength="100" value={form.name} onChange={(event) => set("name", event.target.value)} /></label>
      <label>Type<select value={form.provider_type} onChange={(event) => set("provider_type", event.target.value)}>{["local", "internal", "pickup", "external"].map((type) => <option key={type} value={type}>{type}</option>)}</select></label>
      <label>Display order<input required type="number" min="0" step="1" value={form.display_order} onChange={(event) => set("display_order", event.target.value)} /></label>
      <label>Shipping fee (UGX)<input type="number" min="0" step="0.01" value={form.shipping_fee_ugx ?? ""} onChange={(event) => set("shipping_fee_ugx", event.target.value)} /></label>
      <label>Shipping fee (USD)<input type="number" min="0" step="0.01" value={form.shipping_fee_usd ?? ""} onChange={(event) => set("shipping_fee_usd", event.target.value)} /></label>
      <label>Description<textarea maxLength="5000" value={form.description ?? ""} onChange={(event) => set("description", event.target.value)} /></label>
      <label>Contact phone<input maxLength="32" value={form.contact_phone ?? ""} onChange={(event) => set("contact_phone", event.target.value)} /></label>
      <label>Contact email<input type="email" value={form.contact_email ?? ""} onChange={(event) => set("contact_email", event.target.value)} /></label>
      <label>Website<input type="url" value={form.website ?? ""} onChange={(event) => set("website", event.target.value)} /></label>
      {metadataFields.map((key) => <label key={key}>{key.replaceAll("_", " ")}<input maxLength="500" value={form[key] ?? ""} onChange={(event) => set(key, event.target.value)} /></label>)}
      <label><input type="checkbox" checked={form.is_enabled} onChange={(event) => set("is_enabled", event.target.checked)} /> Enabled</label>
    </div>
    {error && <p role="alert" className="order-error">{error}</p>}
    <div className="order-actions"><button type="submit" disabled={busy}>{busy ? "Saving…" : "Save provider"}</button><button type="button" disabled={busy} onClick={onCancel}>Cancel</button></div>
  </form>;
}

export default function DeliveryProviders() {
  const [providers, setProviders] = useState(null);
  const [editing, setEditing] = useState(null);
  const [creating, setCreating] = useState(false);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [revision, setRevision] = useState(0);
  const submitting = useRef(false);
  useEffect(() => {
    let active = true;
    setLoading(true);
    listDeliveryProviders().then((data) => { if (active) setProviders(data); })
      .catch((failure) => { if (active) setError(failure.message); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [revision]);
  async function perform(operation, message) {
    if (submitting.current) return;
    submitting.current = true; setBusy(true); setError(""); setNotice("");
    try { const result = await operation(); setNotice(typeof message === "function" ? message(result) : message); setCreating(false); setEditing(null); setRevision((value) => value + 1); }
    catch (failure) { setError(failure.message); }
    finally { submitting.current = false; setBusy(false); }
  }
  return <section className="order-management">
    <div className="order-heading"><h2>Delivery providers</h2><div className="order-actions"><Link to="/adminmeadi/deliveries">Deliveries</Link><button type="button" disabled={busy} onClick={() => { setCreating(true); setEditing(null); setError(""); }}>Add provider</button></div></div>
    {notice && <p role="status" className="order-success">{notice}</p>}
    {error && !creating && !editing && <p role="alert" className="order-error">{error} <button type="button" onClick={() => setRevision((value) => value + 1)}>Retry</button></p>}
    {(creating || editing) && <ProviderForm key={editing?.id ?? "new"} provider={editing} busy={busy} error={error}
      onCancel={() => { setCreating(false); setEditing(null); setError(""); }}
      onSave={(data) => perform(() => editing ? updateDeliveryProvider(editing.id, data) : createDeliveryProvider(data), editing ? "Provider updated." : "Provider created.")} />}
    {loading && <p role="status">Loading providers…</p>}
    {!loading && providers && (providers.length ? <div className="admin-books-scroll"><table className="admin-books-table"><thead><tr><th>Name</th><th>Code</th><th>Type</th><th>UGX fee</th><th>USD fee</th><th>Contact</th><th>Order</th><th>Status</th><th>Actions</th></tr></thead><tbody>
      {providers.map((provider) => <tr key={provider.id}><td>{provider.name}<br /><small>{provider.description || "No description"}</small></td><td>{provider.code}</td><td>{provider.provider_type}</td>
        <td>{provider.shipping_fee_ugx == null ? "Not configured" : `UGX ${provider.shipping_fee_ugx}`}</td><td>{provider.shipping_fee_usd == null ? "Not configured" : `USD ${provider.shipping_fee_usd}`}</td>
        <td>{provider.contact_phone || provider.contact_email || "—"}</td><td>{provider.display_order}</td><td>{provider.is_enabled ? "Enabled" : "Disabled"}</td>
        <td><div className="order-actions"><button type="button" disabled={busy} onClick={() => { setEditing(provider); setCreating(false); setError(""); }}>Edit</button>
          <button type="button" disabled={busy} onClick={() => perform(() => updateDeliveryProvider(provider.id, { is_enabled: !provider.is_enabled }), provider.is_enabled ? "Provider disabled." : "Provider enabled.")}>{provider.is_enabled ? "Disable" : "Enable"}</button>
          <button type="button" disabled={busy} onClick={() => { if (window.confirm(`Remove ${provider.name}? Referenced providers will be disabled instead.`)) perform(() => deleteDeliveryProvider(provider.id), (result) => result.deleted ? "Provider deleted." : "Referenced provider disabled."); }}>Delete</button>
        </div></td></tr>)}
    </tbody></table></div> : <p className="order-card">No delivery providers configured.</p>)}
  </section>;
}
