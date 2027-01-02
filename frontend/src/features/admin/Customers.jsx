import { useEffect, useRef, useState } from "react";
import {
  addCustomerAddress, createCustomer, deleteCustomerAddress, getCustomer,
  listCustomers, setCustomerStatus, updateCustomer, updateCustomerAddress,
} from "../../services/customerService.js";
import "./Customers.css";

const date = (value) => value ? new Date(value).toLocaleString() : "Never";
const emptyAddress = {
  recipient_name: "", phone: "", country: "", region: "", city: "", district: "",
  street_address: "", postal_code: "", address_type: "home",
  is_default_shipping: false, is_default_billing: false,
};

function CustomerForm({ customer, onSave, onCancel, busy, error }) {
  const [values, setValues] = useState(() => ({
    first_name: customer?.first_name ?? "", last_name: customer?.last_name ?? "",
    email: customer?.email ?? "", phone: customer?.phone ?? "",
  }));
  const change = (event) => setValues((current) => ({ ...current, [event.target.name]: event.target.value }));
  return <form className="customer-panel customer-form" onSubmit={(event) => {
    event.preventDefault();
    onSave({ ...values, phone: values.phone.trim() || null });
  }}>
    <h3>{customer ? "Edit customer" : "Add customer"}</h3>
    <div className="customer-form-grid">
      {[["first_name", "First name"], ["last_name", "Last name"], ["email", "Email"], ["phone", "Phone (optional)" ]].map(([key, label]) =>
        <label key={key}>{label}<input name={key} type={key === "email" ? "email" : "text"}
          required={key !== "phone"} maxLength={key === "email" ? 254 : key === "phone" ? 32 : 100}
          value={values[key]} onChange={change} disabled={busy} /></label>)}
    </div>
    {customer && <p>Changing the email revokes sessions and requires the new address to be verified.</p>}
    {!customer && <p>The new account receives a private random password. Customer sign-in requires a separate email verification and password setup step.</p>}
    {error && <p role="alert" className="customer-error">{error}</p>}
    <div className="customer-actions"><button disabled={busy} type="submit">{busy ? "Saving…" : "Save customer"}</button>
      <button disabled={busy} type="button" onClick={onCancel}>Cancel</button></div>
  </form>;
}

function AddressForm({ address, onSave, onCancel, busy, error }) {
  const [values, setValues] = useState(() => ({ ...emptyAddress, ...address }));
  const change = (event) => setValues((current) => ({ ...current,
    [event.target.name]: event.target.type === "checkbox" ? event.target.checked : event.target.value }));
  return <form className="customer-panel customer-form" onSubmit={(event) => {
    event.preventDefault();
    const { id, customer_id, ...payload } = values;
    onSave({ ...payload, district: (payload.district ?? "").trim() || null,
      postal_code: (payload.postal_code ?? "").trim() || null });
  }}>
    <h3>{address ? "Edit address" : "Add address"}</h3>
    <div className="customer-form-grid">
      {[
        ["recipient_name", "Recipient", 200], ["phone", "Phone", 32], ["country", "Country", 100],
        ["region", "Region or state", 100], ["city", "City", 100], ["district", "District or area (optional)", 100],
        ["street_address", "Street address", 255], ["postal_code", "Postal code (optional)", 32],
      ].map(([key, label, length]) => <label key={key}>{label}<input name={key} maxLength={length}
        required={!(["district", "postal_code"].includes(key))} value={values[key] ?? ""}
        onChange={change} disabled={busy} /></label>)}
      <label>Address type<select name="address_type" value={values.address_type} onChange={change} disabled={busy}>
        <option value="home">Home</option><option value="work">Work</option><option value="other">Other</option>
      </select></label>
      <label className="customer-check"><input type="checkbox" name="is_default_shipping" checked={values.is_default_shipping}
        onChange={change} disabled={busy} />Default shipping</label>
      <label className="customer-check"><input type="checkbox" name="is_default_billing" checked={values.is_default_billing}
        onChange={change} disabled={busy} />Default billing</label>
    </div>
    {error && <p role="alert" className="customer-error">{error}</p>}
    <div className="customer-actions"><button disabled={busy} type="submit">{busy ? "Saving…" : "Save address"}</button>
      <button disabled={busy} type="button" onClick={onCancel}>Cancel</button></div>
  </form>;
}

export default function Customers() {
  const [query, setQuery] = useState({ search: "", status: "", page: 1 });
  const [page, setPage] = useState(null);
  const [selectedId, setSelectedId] = useState(null);
  const [detail, setDetail] = useState(null);
  const [mode, setMode] = useState("list");
  const [address, setAddress] = useState(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [revision, setRevision] = useState(0);
  const submitting = useRef(false);
  const refresh = () => setRevision((value) => value + 1);

  useEffect(() => {
    let active = true;
    setLoading(true); setError("");
    const timer = setTimeout(() => {
      listCustomers(query).then((data) => { if (active) setPage(data); })
        .catch((failure) => { if (active) setError(failure.message); })
        .finally(() => { if (active) setLoading(false); });
    }, query.search ? 250 : 0);
    return () => { active = false; clearTimeout(timer); };
  }, [query, revision]);

  useEffect(() => {
    if (!selectedId) return undefined;
    let active = true;
    getCustomer(selectedId).then((data) => { if (active) setDetail(data); })
      .catch((failure) => { if (active) setError(failure.message); });
    return () => { active = false; };
  }, [selectedId, revision]);

  async function perform(operation, message, after) {
    if (submitting.current) return;
    submitting.current = true;
    setBusy(true); setError(""); setNotice("");
    try {
      const result = await operation();
      if (result?.addresses) { setDetail(result); setSelectedId(result.id); }
      setNotice(message);
      setMode(after ?? "detail");
      refresh();
    } catch (failure) { setError(failure.message); }
    finally { submitting.current = false; setBusy(false); }
  }

  const open = (id) => { setDetail(null); setSelectedId(id); setMode("detail"); setError(""); setNotice(""); };
  const back = () => { setMode("list"); setSelectedId(null); setDetail(null); setError(""); refresh(); };
  const changeQuery = (key, value) => setQuery((current) => ({ ...current, [key]: value, page: 1 }));

  return <section className="customer-management">
    <div className="customer-heading"><h2>Customers</h2>
      {mode === "list" ? <button onClick={() => { setMode("create"); setError(""); }}>Add customer</button>
        : <button type="button" onClick={back} disabled={busy}>Back to customers</button>}</div>
    {notice && <p role="status" className="customer-success">{notice}</p>}
    {mode === "list" && <>
      {page && <div className="customer-overview">
        {[["Total customers", page.overview.total], ["Active", page.overview.active],
          ["Suspended", page.overview.suspended], ["Registered in 30 days", page.overview.recent]].map(([label, value]) =>
          <div className="customer-panel" key={label}><span>{label}</span><strong>{value}</strong></div>)}
      </div>}
      <div className="customer-filters"><label>Search name, email, or phone<input type="search" value={query.search}
        onChange={(event) => changeQuery("search", event.target.value)} /></label>
        <label>Status<select value={query.status} onChange={(event) => changeQuery("status", event.target.value)}>
          <option value="">All</option><option value="active">Active</option>
          <option value="suspended">Suspended</option><option value="deactivated">Deactivated</option>
        </select></label></div>
      {loading && <p role="status">Loading customers…</p>}
      {error && <p role="alert" className="customer-error">{error} <button onClick={refresh}>Retry</button></p>}
      {page && !loading && (page.items.length ? <>
        <div className="admin-books-scroll"><table className="admin-books-table">
          <thead><tr><th>Name</th><th>Email</th><th>Phone</th><th>Status</th><th>Registered</th><th>Last login</th><th>Action</th></tr></thead>
          <tbody>{page.items.map((customer) => <tr key={customer.id}>
            <td>{[customer.first_name, customer.last_name].filter(Boolean).join(" ") || "Name pending"}</td>
            <td>{customer.email || "Email pending"}</td><td>{customer.phone || "—"}</td><td>{customer.status}</td>
            <td>{customer.created_at ? date(customer.created_at) : "Unknown"}</td><td>{date(customer.last_login_at)}</td>
            <td><button type="button" onClick={() => open(customer.id)}>View details</button></td>
          </tr>)}</tbody></table></div>
        <div className="customer-pagination"><span>Page {page.page} of {Math.max(1, Math.ceil(page.total / page.per_page))} · {page.total} customers</span>
          <button disabled={query.page === 1} onClick={() => setQuery((current) => ({ ...current, page: current.page - 1 }))}>Previous</button>
          <button disabled={page.page * page.per_page >= page.total} onClick={() => setQuery((current) => ({ ...current, page: current.page + 1 }))}>Next</button>
        </div></> : <p className="customer-panel">No customers match this search.</p>)}
    </>}
    {mode === "create" && <CustomerForm busy={busy} error={error} onCancel={back}
      onSave={(values) => perform(() => createCustomer(values), "Customer created. Email verification is required.")} />}
    {selectedId && mode === "detail" && <>
      {!detail && <p role="status">Loading customer details…</p>}
      {error && <p role="alert" className="customer-error">{error} <button onClick={refresh}>Retry</button></p>}
      {detail && <>
        <div className="customer-panel"><h3>{[detail.first_name, detail.last_name].filter(Boolean).join(" ") || "Name pending"}</h3>
          <dl className="customer-detail-grid">
            <div><dt>Email</dt><dd>{detail.email || "Pending"}</dd></div><div><dt>Phone</dt><dd>{detail.phone || "—"}</dd></div>
            <div><dt>Status</dt><dd>{detail.status}</dd></div><div><dt>Email verified</dt><dd>{detail.email_verified ? "Yes" : "No"}</dd></div>
            <div><dt>Registered</dt><dd>{detail.created_at ? date(detail.created_at) : "Unknown"}</dd></div><div><dt>Updated</dt><dd>{date(detail.updated_at)}</dd></div>
            <div><dt>Last login</dt><dd>{date(detail.last_login_at)}</dd></div>
          </dl>
          <div className="customer-actions"><button disabled={busy} onClick={() => setMode("edit")}>Edit details</button>
            {detail.status !== "active" && <button disabled={busy} onClick={() => perform(() => setCustomerStatus(detail.id, "active"), "Customer activated.")}>Activate</button>}
            {detail.status !== "suspended" && <button disabled={busy} onClick={() => perform(() => setCustomerStatus(detail.id, "suspended"), "Customer suspended; sessions revoked.")}>Suspend</button>}
            {detail.status !== "deactivated" && <button disabled={busy} onClick={() => perform(() => setCustomerStatus(detail.id, "deactivated"), "Customer deactivated; sessions revoked.")}>Deactivate</button>}
          </div></div>
        <div className="customer-panel"><div className="customer-heading"><h3>Addresses</h3>
          <button onClick={() => { setAddress(null); setMode("address"); setError(""); }}>Add address</button></div>
          {detail.addresses.length ? detail.addresses.map((item) => <div className="customer-address" key={item.id}>
            <div><strong>{item.recipient_name}</strong> · {item.address_type}
              {item.is_default_shipping && <span> · Default shipping</span>}{item.is_default_billing && <span> · Default billing</span>}
              <p>{item.street_address}, {item.district && `${item.district}, `}{item.city}, {item.region}, {item.country} {item.postal_code}</p>
              <p>{item.phone}</p></div>
            <div className="customer-actions"><button disabled={busy} onClick={() => { setAddress(item); setMode("address"); setError(""); }}>Edit</button>
              <button disabled={busy || item.is_default_shipping} onClick={() => perform(() => updateCustomerAddress(detail.id, item.id, { is_default_shipping: true }), "Default shipping address updated.")}>Set shipping default</button>
              <button disabled={busy || item.is_default_billing} onClick={() => perform(() => updateCustomerAddress(detail.id, item.id, { is_default_billing: true }), "Default billing address updated.")}>Set billing default</button>
              <button disabled={busy} onClick={() => { if (window.confirm("Delete this address permanently?")) perform(() => deleteCustomerAddress(detail.id, item.id), "Address deleted."); }}>Delete</button>
            </div></div>) : <p>No addresses saved.</p>}
        </div>
        <div className="customer-panel"><h3>Orders</h3><p>Order history will appear here when Order Management is built.</p></div>
      </>}
    </>}
    {selectedId && mode === "edit" && detail && <CustomerForm key={detail.id} customer={detail} busy={busy} error={error}
      onCancel={() => setMode("detail")} onSave={(values) => perform(() => updateCustomer(detail.id, values), "Customer updated.")} />}
    {selectedId && mode === "address" && detail && <AddressForm key={address?.id ?? "new"} address={address} busy={busy} error={error}
      onCancel={() => setMode("detail")} onSave={(values) => perform(() => address
        ? updateCustomerAddress(detail.id, address.id, values)
        : addCustomerAddress(detail.id, values), "Address saved.")} />}
  </section>;
}
