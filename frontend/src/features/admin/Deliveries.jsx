import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { getOrder, listOrders } from "../../services/orderService.js";
import { changeDeliveryStatus, createDelivery, getDelivery, listDeliveries, listDeliveryProviders, updateDelivery } from "../../services/deliveryService.js";
import { addressPayload, dateLabel, deliveryStatuses, nextDeliveryStatuses, statusLabel } from "./deliveryView.js";
import "./Orders.css";

const emptyAddress = { recipient_name: "", phone: "", country: "", region: "", city: "", district: "", street_address: "", postal_code: "", address_type: "home" };
const money = (amount, currency) => `${currency} ${Number(amount).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
const dateOnly = (value) => value ? String(value).slice(0, 10) : "";

function AddressFields({ address, setAddress }) {
  const set = (key, value) => setAddress((current) => ({ ...current, [key]: value }));
  return <div className="order-form-grid">
    {[["recipient_name", "Address recipient"], ["phone", "Address phone"], ["country", "Country"], ["region", "Region"], ["city", "City"], ["district", "District"], ["street_address", "Street address"], ["postal_code", "Postal code"]].map(([key, label]) =>
      <label key={key}>{label}<input required={["recipient_name", "phone", "country", "region", "city", "street_address"].includes(key)} maxLength={key === "street_address" ? 255 : 200}
        value={address[key] ?? ""} onChange={(event) => set(key, event.target.value)} /></label>)}
    <label>Address type<select value={address.address_type} onChange={(event) => set("address_type", event.target.value)}>
      {["home", "work", "other"].map((type) => <option key={type} value={type}>{type}</option>)}
    </select></label>
  </div>;
}

function DeliveryList({ providers, reload }) {
  const [filters, setFilters] = useState({ search: "", status: "", providerId: "", dateFrom: "", dateTo: "", sortBy: "created_at", sortDirection: "desc", page: 1 });
  const [result, setResult] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [refresh, setRefresh] = useState(0);
  const setFilter = (key, value) => setFilters((current) => ({ ...current, [key]: value, page: key === "page" ? value : 1 }));
  useEffect(() => {
    let active = true;
    setLoading(true); setError("");
    const timer = setTimeout(() => listDeliveries(filters).then((data) => { if (active) setResult(data); })
      .catch((failure) => { if (active) setError(failure.message); })
      .finally(() => { if (active) setLoading(false); }), filters.search ? 250 : 0);
    return () => { active = false; clearTimeout(timer); };
  }, [filters, refresh, reload]);
  return <section className="order-management">
    <div className="order-heading"><h2>Deliveries</h2><div className="order-actions"><Link to="/adminmeadi/delivery-providers">Providers</Link><Link to="/adminmeadi/deliveries/new">Create delivery</Link></div></div>
    <p>Shipment records are managed manually. Carrier tracking and confirmations are not connected.</p>
    <div className="order-card order-filters">
      <label>Search<input type="search" placeholder="Reference, order, customer or tracking" value={filters.search} onChange={(event) => setFilter("search", event.target.value)} /></label>
      <label>Status<select value={filters.status} onChange={(event) => setFilter("status", event.target.value)}><option value="">All statuses</option>{deliveryStatuses.map((status) => <option key={status} value={status}>{statusLabel(status)}</option>)}</select></label>
      <label>Provider<select value={filters.providerId} onChange={(event) => setFilter("providerId", event.target.value)}><option value="">All providers</option>{providers.map((provider) => <option key={provider.id} value={provider.id}>{provider.name}</option>)}</select></label>
      <label>Created from<input type="date" value={filters.dateFrom} onChange={(event) => setFilter("dateFrom", event.target.value)} /></label>
      <label>Created to<input type="date" min={filters.dateFrom || undefined} value={filters.dateTo} onChange={(event) => setFilter("dateTo", event.target.value)} /></label>
      <label>Sort by<select value={filters.sortBy} onChange={(event) => setFilter("sortBy", event.target.value)}><option value="created_at">Creation date</option><option value="estimated_delivery_date">Estimated date</option><option value="status">Status</option></select></label>
      <label>Direction<select value={filters.sortDirection} onChange={(event) => setFilter("sortDirection", event.target.value)}><option value="desc">Descending</option><option value="asc">Ascending</option></select></label>
    </div>
    {loading && <p role="status">Loading deliveries…</p>}
    {error && <p role="alert" className="order-error">{error} <button type="button" onClick={() => setRefresh((value) => value + 1)}>Retry</button></p>}
    {!loading && !error && result && (result.items.length ? <div className="admin-books-scroll"><table className="admin-books-table"><thead><tr>
      <th>Reference</th><th>Order</th><th>Customer</th><th>Provider</th><th>Tracking</th><th>Status</th><th>Estimated</th><th>Created</th>
    </tr></thead><tbody>{result.items.map((delivery) => <tr key={delivery.id}>
      <td><Link to={`/adminmeadi/deliveries/${delivery.id}`}>{delivery.reference}</Link></td><td><Link to={`/adminmeadi/orders/${delivery.order_id}`}>{delivery.order_number}</Link></td>
      <td>{delivery.customer_name}</td><td>{delivery.provider_name}</td><td>{delivery.tracking_number || "—"}</td><td>{statusLabel(delivery.status)}</td>
      <td>{dateOnly(delivery.estimated_delivery_date) || "—"}</td><td>{dateLabel(delivery.created_at)}</td>
    </tr>)}</tbody></table></div> : <p className="order-card">No deliveries match these filters.</p>)}
    {result && !error && <div className="order-actions order-pages"><button type="button" disabled={loading || filters.page <= 1} onClick={() => setFilter("page", filters.page - 1)}>Previous</button>
      <span>Page {result.page} of {Math.max(1, Math.ceil(result.total / result.per_page))} · {result.total} deliveries</span>
      <button type="button" disabled={loading || filters.page * result.per_page >= result.total} onClick={() => setFilter("page", filters.page + 1)}>Next</button></div>}
  </section>;
}

function DeliveryCreation({ providers, onSaved, busy, error }) {
  const [orders, setOrders] = useState(null);
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [orderId, setOrderId] = useState("");
  const [order, setOrder] = useState(null);
  const [loadError, setLoadError] = useState("");
  const [providerId, setProviderId] = useState("");
  const [address, setAddress] = useState(emptyAddress);
  const [recipientName, setRecipientName] = useState("");
  const [recipientPhone, setRecipientPhone] = useState("");
  const [tracking, setTracking] = useState("");
  const [estimate, setEstimate] = useState("");
  const [notes, setNotes] = useState("");
  const [adminNotes, setAdminNotes] = useState("");
  useEffect(() => {
    let active = true;
    const timer = setTimeout(() => listOrders({ search, status: "ready_for_shipment", page, perPage: 100 })
      .then((data) => { if (active) setOrders(data); }).catch((failure) => { if (active) setLoadError(failure.message); }), search ? 250 : 0);
    return () => { active = false; clearTimeout(timer); };
  }, [search, page]);
  useEffect(() => {
    if (!orderId) { setOrder(null); return undefined; }
    let active = true;
    setOrder(null);
    getOrder(orderId).then((data) => {
      if (!active) return;
      setOrder(data);
      const snapshot = { ...emptyAddress, ...data.shipping_address };
      setAddress(snapshot); setRecipientName(snapshot.recipient_name); setRecipientPhone(snapshot.phone);
    }).catch((failure) => { if (active) setLoadError(failure.message); });
    return () => { active = false; };
  }, [orderId]);
  const eligible = order?.status === "ready_for_shipment" && order.inventory_deducted && order.items.some((item) => item.book_format === "physical");
  function submit(event) {
    event.preventDefault();
    if (!eligible) { setLoadError("Select a ready physical-book order with inventory reserved."); return; }
    onSaved({ order_id: Number(orderId), provider_id: Number(providerId), recipient_name: recipientName.trim(), recipient_phone: recipientPhone.trim(),
      address_snapshot: addressPayload(address), shipping_fee: order.shipping_fee, currency: order.currency,
      tracking_number: tracking.trim() || null, estimated_delivery_date: estimate || null,
      delivery_notes: notes.trim() || null, administrator_notes: adminNotes.trim() || null });
  }
  return <form className="order-management" onSubmit={submit}>
    <div className="order-heading"><h2>Create delivery</h2><Link to="/adminmeadi/deliveries">Back to deliveries</Link></div>
    {(error || loadError) && <p role="alert" className="order-error">{error || loadError}</p>}
    <div className="order-card"><h3>Order</h3><div className="order-form-grid">
      <label>Find ready order<input type="search" value={search} onChange={(event) => { setSearch(event.target.value); setPage(1); }} /></label>
      <label>Select order<select required value={orderId} onChange={(event) => setOrderId(event.target.value)}><option value="">Select order</option>
        {orders?.items.map((item) => <option key={item.id} value={item.id}>{item.order_number} · {item.customer_name}</option>)}
      </select></label></div>
      {orders && <div className="order-actions"><button type="button" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous orders</button><span>Page {page} of {Math.max(1, Math.ceil(orders.total / orders.per_page))}</span><button type="button" disabled={page * orders.per_page >= orders.total} onClick={() => setPage(page + 1)}>Next orders</button></div>}
      {orders?.items.length === 0 && <p>No ready orders found. <Link to="/adminmeadi/orders">Manage orders</Link></p>}
      {order && <p>Order {order.order_number} · {order.customer_name} · Shipping fee {money(order.shipping_fee, order.currency)} · {eligible ? "Eligible" : "Not eligible for physical delivery"}</p>}
    </div>
    <div className="order-card"><h3>Provider and shipment</h3><div className="order-form-grid">
      <label>Enabled provider<select required value={providerId} onChange={(event) => setProviderId(event.target.value)}><option value="">Select provider</option>{providers.filter((item) => item.is_enabled).map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
      <label>Tracking number<input maxLength="120" value={tracking} onChange={(event) => setTracking(event.target.value)} /></label>
      <label>Estimated delivery date<input type="date" value={estimate} onChange={(event) => setEstimate(event.target.value)} /></label>
      <label>Recipient name<input required maxLength="200" value={recipientName} onChange={(event) => setRecipientName(event.target.value)} /></label>
      <label>Recipient phone<input required maxLength="32" value={recipientPhone} onChange={(event) => setRecipientPhone(event.target.value)} /></label>
      <label>Delivery notes<textarea maxLength="5000" value={notes} onChange={(event) => setNotes(event.target.value)} /></label>
      <label>Private administrator notes<textarea maxLength="5000" value={adminNotes} onChange={(event) => setAdminNotes(event.target.value)} /></label>
    </div><p>Shipping fee and currency come from the selected order.</p></div>
    <div className="order-card"><h3>Delivery address snapshot</h3><AddressFields address={address} setAddress={setAddress} /></div>
    <button type="submit" disabled={busy || !eligible || !providerId}>{busy ? "Creating…" : "Create delivery"}</button>
  </form>;
}

function DeliveryDetails({ delivery, providers, busy, error, notice, onSaved }) {
  const [editing, setEditing] = useState(false);
  const [providerId, setProviderId] = useState(String(delivery.provider_id));
  const [tracking, setTracking] = useState(delivery.tracking_number ?? "");
  const [estimate, setEstimate] = useState(dateOnly(delivery.estimated_delivery_date));
  const [notes, setNotes] = useState(delivery.delivery_notes ?? "");
  const [adminNotes, setAdminNotes] = useState(delivery.administrator_notes ?? "");
  const [correcting, setCorrecting] = useState(false);
  const [address, setAddress] = useState(delivery.address_snapshot);
  const [recipientName, setRecipientName] = useState(delivery.recipient_name);
  const [recipientPhone, setRecipientPhone] = useState(delivery.recipient_phone);
  const [correctionReason, setCorrectionReason] = useState("");
  const [status, setStatus] = useState("");
  const [reason, setReason] = useState("");
  const next = nextDeliveryStatuses(delivery.status, delivery.shipped_at);
  const requiresReason = ["failed", "returned", "cancelled"].includes(status) || delivery.status === "failed";
  function submitEdit(event) {
    event.preventDefault();
    const changes = {};
    if (Number(providerId) !== delivery.provider_id) changes.provider_id = Number(providerId);
    if ((tracking.trim() || null) !== delivery.tracking_number) changes.tracking_number = tracking.trim() || null;
    if ((estimate || null) !== delivery.estimated_delivery_date) changes.estimated_delivery_date = estimate || null;
    if ((notes.trim() || null) !== delivery.delivery_notes) changes.delivery_notes = notes.trim() || null;
    if ((adminNotes.trim() || null) !== delivery.administrator_notes) changes.administrator_notes = adminNotes.trim() || null;
    if (Object.keys(changes).length) onSaved(() => updateDelivery(delivery.id, changes), "Delivery updated.", true);
    else setEditing(false);
  }
  function submitStatus(event) {
    event.preventDefault();
    if (!status) return;
    if (["shipped", "delivered", "returned", "cancelled"].includes(status) && !window.confirm(`Confirm marking ${delivery.reference} ${statusLabel(status)}?`)) return;
    onSaved(() => changeDeliveryStatus(delivery.id, { status, reason: reason.trim() || null }), "Delivery status updated.");
  }
  function submitCorrection(event) {
    event.preventDefault();
    if (!window.confirm("Confirm this correction to the delivery contact and address?")) return;
    onSaved(() => updateDelivery(delivery.id, { address_snapshot: addressPayload(address), recipient_name: recipientName.trim(), recipient_phone: recipientPhone.trim(),
      address_correction_reason: correctionReason.trim() }), "Delivery address corrected.", true);
  }
  return <section className="order-management">
    <div className="order-heading"><h2>Delivery {delivery.reference}</h2><Link to="/adminmeadi/deliveries">Back to deliveries</Link></div>
    {notice && <p role="status" className="order-success">{notice}</p>}
    {error && <p role="alert" className="order-error">{error}</p>}
    <div className="order-form-grid"><div className="order-card"><h3>Shipment</h3>
      <p>Status: <strong>{statusLabel(delivery.status)}</strong></p><p>Provider: {delivery.provider_name} · {delivery.provider_type}</p><p>Tracking: {delivery.tracking_number || "Not assigned"}</p>
      <p>Shipping fee: {money(delivery.shipping_fee, delivery.currency)}</p><p>Estimated: {dateOnly(delivery.estimated_delivery_date) || "Not set"}</p>
      <p>Shipped: {dateLabel(delivery.shipped_at)} · Delivered: {dateLabel(delivery.delivered_at)}</p>
      <p>Created: {dateLabel(delivery.created_at)} · Updated: {dateLabel(delivery.updated_at)}</p>
    </div><div className="order-card"><h3>Order and customer</h3>
      <p><Link to={`/adminmeadi/orders/${delivery.order_id}`}>{delivery.order_number}</Link> · {delivery.customer_name}</p>
      <p>{delivery.customer_email}</p><p>Order: {statusLabel(delivery.order_status)} · Fulfillment: {statusLabel(delivery.order_fulfillment_status)} · Payment: {statusLabel(delivery.order_payment_status)}</p>
      <h3>Recipient</h3><p>{delivery.recipient_name} · {delivery.recipient_phone}</p>
      <p>{delivery.address_snapshot.recipient_name}<br />{delivery.address_snapshot.street_address}{delivery.address_snapshot.district ? `, ${delivery.address_snapshot.district}` : ""}<br />
        {delivery.address_snapshot.city}, {delivery.address_snapshot.region}, {delivery.address_snapshot.country} {delivery.address_snapshot.postal_code || ""}<br />{delivery.address_snapshot.phone}</p>
    </div></div>
    <div className="order-card"><h3>Notes</h3><p>Delivery: {delivery.delivery_notes || "None"}</p><p>Private administrator: {delivery.administrator_notes || "None"}</p></div>
    <div className="order-card"><div className="order-heading"><h3>Edit delivery</h3><button type="button" onClick={() => setEditing((value) => !value)} disabled={busy}>{editing ? "Cancel" : "Edit"}</button></div>
      {editing && <form onSubmit={submitEdit}><div className="order-form-grid">
        <label>Provider<select value={providerId} disabled={!!delivery.shipped_at} onChange={(event) => setProviderId(event.target.value)}>{providers.filter((item) => item.is_enabled || item.id === delivery.provider_id).map((item) => <option key={item.id} value={item.id}>{item.name}{item.is_enabled ? "" : " (disabled)"}</option>)}</select></label>
        <label>Tracking number<input maxLength="120" value={tracking} onChange={(event) => setTracking(event.target.value)} /></label>
        <label>Estimated delivery date<input type="date" value={estimate} onChange={(event) => setEstimate(event.target.value)} /></label>
        <label>Delivery notes<textarea maxLength="5000" value={notes} onChange={(event) => setNotes(event.target.value)} /></label>
        <label>Private administrator notes<textarea maxLength="5000" value={adminNotes} onChange={(event) => setAdminNotes(event.target.value)} /></label>
      </div><p>Contact and address corrections use a separate, reasoned action.</p><button type="submit" disabled={busy}>{busy ? "Saving…" : "Save changes"}</button></form>}
    </div>
    {!delivery.shipped_at && !["delivered", "returned", "cancelled"].includes(delivery.status) && <div className="order-card">
      <div className="order-heading"><h3>Correct contact or address</h3><button type="button" disabled={busy} onClick={() => setCorrecting((value) => !value)}>{correcting ? "Cancel" : "Correct"}</button></div>
      {correcting && <form onSubmit={submitCorrection}><p>The original order shipping snapshot remains unchanged. This action records a reason in delivery history.</p>
        <div className="order-form-grid"><label>Recipient name<input required maxLength="200" value={recipientName} onChange={(event) => setRecipientName(event.target.value)} /></label>
          <label>Recipient phone<input required maxLength="32" value={recipientPhone} onChange={(event) => setRecipientPhone(event.target.value)} /></label></div>
        <AddressFields address={address} setAddress={setAddress} />
        <label>Correction reason<textarea required minLength="3" maxLength="2000" value={correctionReason} onChange={(event) => setCorrectionReason(event.target.value)} /></label>
        <button type="submit" disabled={busy || correctionReason.trim().length < 3}>{busy ? "Saving…" : "Save correction"}</button>
      </form>}
    </div>}
    {next.length > 0 && <form className="order-card" onSubmit={submitStatus}><h3>Change status</h3><div className="order-form-grid"><label>Next status<select required value={status} onChange={(event) => setStatus(event.target.value)}><option value="">Select next status</option>{next.map((item) => <option key={item} value={item}>{statusLabel(item)}</option>)}</select></label>
      <label>Reason{requiresReason ? " (required)" : " (optional)"}<textarea required={requiresReason} minLength={requiresReason ? 3 : undefined} maxLength="2000" value={reason} onChange={(event) => setReason(event.target.value)} /></label></div>
      <p>Shipment changes update order fulfillment. No carrier action or payment change occurs.</p><button type="submit" disabled={busy || !status || (requiresReason && reason.trim().length < 3)}>{busy ? "Updating…" : "Update status"}</button>
    </form>}
    <div className="order-card"><h3>Status history</h3><ol>{delivery.history.map((item) => <li key={item.id}><strong>{statusLabel(item.new_status)}</strong> · {dateLabel(item.created_at)} · Administrator #{item.changed_by}{item.reason ? ` · ${item.reason}` : ""}</li>)}</ol></div>
  </section>;
}

export default function Deliveries() {
  const { deliveryId } = useParams();
  const navigate = useNavigate();
  const creating = deliveryId === "new";
  const [providers, setProviders] = useState(null);
  const [delivery, setDelivery] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [revision, setRevision] = useState(0);
  const submitting = useRef(false);
  useEffect(() => {
    let active = true;
    setLoading(true); setError("");
    Promise.all([listDeliveryProviders(), deliveryId && !creating ? getDelivery(deliveryId) : Promise.resolve(null)])
      .then(([providerData, deliveryData]) => { if (active) { setProviders(providerData); setDelivery(deliveryData); } })
      .catch((failure) => { if (active) setError(failure.message); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [deliveryId, creating, revision]);
  async function perform(operation, message, closeEditor = false) {
    if (submitting.current) return;
    submitting.current = true; setBusy(true); setError(""); setNotice("");
    try {
      const result = await operation();
      setNotice(message);
      if (creating) navigate(`/adminmeadi/deliveries/${result.id}`);
      else { setDelivery(result); if (closeEditor) setRevision((value) => value + 1); }
    } catch (failure) { setError(failure.message); }
    finally { submitting.current = false; setBusy(false); }
  }
  if (loading) return <p role="status">Loading delivery management…</p>;
  if (error && !providers) return <section className="order-management"><p role="alert" className="order-error">{error} <button type="button" onClick={() => setRevision((value) => value + 1)}>Retry</button></p></section>;
  if (creating) return <DeliveryCreation providers={providers || []} busy={busy} error={error} onSaved={(data) => perform(() => createDelivery(data), "Delivery created.")} />;
  if (deliveryId) return delivery ? <DeliveryDetails key={`${delivery.id}-${delivery.updated_at}`} delivery={delivery} providers={providers || []} busy={busy} error={error} notice={notice} onSaved={perform} /> : <p role="alert">Delivery not found.</p>;
  return <DeliveryList providers={providers || []} reload={revision} />;
}
