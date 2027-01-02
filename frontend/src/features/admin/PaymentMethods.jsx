import { useEffect, useRef, useState } from "react";
import { createPaymentMethod, listPaymentMethods, setPaymentMethodEnabled, updatePaymentMethod } from "../../services/paymentService.js";
import "./Orders.css";
import "./Payments.css";

const empty = { code: "", name: "", provider: "manual", method_type: "bank_transfer",
  description: "", is_enabled: true, display_order: 0, instructions: "", merchant_label: "", account_name: "", account_number: "" };
const providers = ["manual", "mtn", "airtel", "pesapal", "flutterwave", "unconfigured"];
const types = ["mobile_money", "card", "bank_transfer", "cash_on_delivery"];

function MethodForm({ method, busy, error, onSave, onCancel }) {
  const [value, setValue] = useState(() => ({ ...empty, ...method, ...method?.public_metadata }));
  const set = (key, next) => setValue((current) => ({ ...current, [key]: next }));
  const submit = (event) => {
    event.preventDefault();
    const public_metadata = Object.fromEntries(["instructions", "merchant_label", "account_name", "account_number"]
      .filter((key) => value[key].trim()).map((key) => [key, value[key].trim()]));
    const shared = { name: value.name.trim(), description: value.description.trim() || null,
      display_order: Number(value.display_order), is_enabled: value.is_enabled, public_metadata };
    onSave(method ? shared : { ...shared, code: value.code.trim(), provider: value.provider, method_type: value.method_type });
  };
  return <form className="order-card" onSubmit={submit}><h3>{method ? `Edit ${method.name}` : "Add payment method"}</h3>
    <p>Only public display information belongs here. Gateway credentials must be configured separately when an integration is built.</p>
    <div className="order-form-grid">
      {!method && <><label>Code<input required pattern="[a-z][a-z0-9_]{1,49}" maxLength="50" value={value.code} onChange={(event) => set("code", event.target.value)} /></label>
        <label>Provider<select value={value.provider} onChange={(event) => set("provider", event.target.value)}>{providers.map((provider) => <option key={provider}>{provider}</option>)}</select></label>
        <label>Method type<select value={value.method_type} onChange={(event) => set("method_type", event.target.value)}>{types.map((type) => <option key={type}>{type}</option>)}</select></label></>}
      <label>Display name<input required minLength="2" maxLength="100" value={value.name} onChange={(event) => set("name", event.target.value)} /></label>
      <label>Display order<input required type="number" min="0" step="1" value={value.display_order} onChange={(event) => set("display_order", event.target.value)} /></label>
      <label>Description<textarea maxLength="5000" value={value.description ?? ""} onChange={(event) => set("description", event.target.value)} /></label>
      {[["instructions", "Public instructions"], ["merchant_label", "Merchant label"], ["account_name", "Account name"], ["account_number", "Public account number"]]
        .map(([key, label]) => <label key={key}>{label}<input maxLength="500" value={value[key] ?? ""} onChange={(event) => set(key, event.target.value)} /></label>)}
      <label className="payment-check"><input type="checkbox" checked={value.is_enabled} onChange={(event) => set("is_enabled", event.target.checked)} />Enabled for manual recording</label>
    </div>
    {error && <p role="alert" className="order-error">{error}</p>}
    <div className="order-actions"><button type="submit" disabled={busy}>{busy ? "Saving…" : "Save method"}</button><button type="button" onClick={onCancel} disabled={busy}>Cancel</button></div>
  </form>;
}

export default function PaymentMethods() {
  const [methods, setMethods] = useState(null);
  const [editing, setEditing] = useState(null);
  const [creating, setCreating] = useState(false);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [revision, setRevision] = useState(0);
  const submitting = useRef(false);
  const refresh = () => setRevision((current) => current + 1);

  useEffect(() => {
    let active = true;
    setLoading(true);
    listPaymentMethods().then((data) => { if (active) setMethods(data); })
      .catch((failure) => { if (active) setError(failure.message); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [revision]);

  async function perform(action, message) {
    if (submitting.current) return;
    submitting.current = true; setBusy(true); setError(""); setNotice("");
    try { await action(); setNotice(message); setCreating(false); setEditing(null); refresh(); }
    catch (failure) { setError(failure.message); }
    finally { submitting.current = false; setBusy(false); }
  }

  return <section className="order-management payment-management">
    <div className="order-heading"><h2>Payment Methods</h2><button type="button" onClick={() => { setCreating(true); setEditing(null); setError(""); }} disabled={busy}>Add method</button></div>
    <p>These configurations control manual records only. External charges and refunds are unavailable until provider integrations are installed.</p>
    {notice && <p role="status" className="order-success">{notice}</p>}
    {error && !creating && !editing && <p role="alert" className="order-error">{error} <button onClick={refresh}>Retry</button></p>}
    {(creating || editing) && <MethodForm key={editing?.id ?? "new"} method={editing} busy={busy} error={error}
      onCancel={() => { setCreating(false); setEditing(null); setError(""); }}
      onSave={(data) => perform(() => editing ? updatePaymentMethod(editing.id, data) : createPaymentMethod(data),
        editing ? "Method updated." : "Method created.")} />}
    {loading && <p role="status">Loading payment methods…</p>}
    {methods && !loading && (methods.length ? <div className="admin-books-scroll"><table className="admin-books-table"><thead><tr>
      <th>Name</th><th>Code</th><th>Provider</th><th>Type</th><th>Order</th><th>Status</th><th>Actions</th>
    </tr></thead><tbody>{methods.map((method) => <tr key={method.id}>
      <td>{method.name}<br /><small>{method.description || "No description"}</small></td><td>{method.code}</td>
      <td>{method.provider}</td><td>{method.method_type.replaceAll("_", " ")}</td><td>{method.display_order}</td>
      <td>{method.is_enabled ? "Enabled" : "Disabled"}</td><td><div className="order-actions">
        <button type="button" disabled={busy} onClick={() => { setEditing(method); setCreating(false); setError(""); }}>Edit</button>
        <button type="button" disabled={busy} onClick={() => perform(() => setPaymentMethodEnabled(method.id, !method.is_enabled),
          method.is_enabled ? "Method disabled." : "Method enabled.")}>{method.is_enabled ? "Disable" : "Enable"}</button>
      </div></td></tr>)}</tbody></table></div> : <p className="order-card">No payment methods configured.</p>)}
  </section>;
}
