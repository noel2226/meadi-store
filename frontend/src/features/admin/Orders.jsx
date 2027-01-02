import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { getAdminBooks } from "../../services/bookService.js";
import { getCustomer, listCustomers } from "../../services/customerService.js";
import { changeOrderStatus, createOrder, getOrder, listOrders, updateOrder } from "../../services/orderService.js";
import "./Orders.css";

const statusLabels = {
  pending: "Pending", confirmed: "Confirmed", processing: "Processing",
  ready_for_shipment: "Ready for shipment", shipped: "Shipped",
  delivered: "Delivered", cancelled: "Cancelled",
};
const paymentLabels = {
  unpaid: "Unpaid", pending: "Pending", paid: "Paid", failed: "Failed",
  refunded: "Refunded", partially_refunded: "Partially refunded",
};
const nextStatuses = {
  pending: ["confirmed", "cancelled"], confirmed: ["processing", "cancelled"],
  processing: ["ready_for_shipment", "cancelled"],
  ready_for_shipment: ["shipped", "cancelled"], shipped: ["delivered"],
  delivered: [], cancelled: [],
};
const displayDate = (value) => new Date(value).toLocaleString();
const money = (value, currency) => `${currency} ${Number(value).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
const customerName = (customer) => [customer.first_name, customer.last_name].filter(Boolean).join(" ") || customer.email || `Customer ${customer.id}`;
const addressLabel = (address) => `${address.recipient_name} · ${address.street_address}, ${address.city}, ${address.country}`;

function AddressBlock({ title, address }) {
  return <div className="order-card"><h3>{title}</h3>
    <p>{address.recipient_name}<br />{address.street_address}{address.district ? `, ${address.district}` : ""}<br />
      {address.city}, {address.region}, {address.country}{address.postal_code ? ` ${address.postal_code}` : ""}<br />
      {address.phone}</p></div>;
}

function OrderCreation({ onCreated, onCancel, busy, error }) {
  const [customers, setCustomers] = useState(null);
  const [customerSearch, setCustomerSearch] = useState("");
  const [customerPage, setCustomerPage] = useState(1);
  const [customerId, setCustomerId] = useState("");
  const [customer, setCustomer] = useState(null);
  const [books, setBooks] = useState(null);
  const [bookSearch, setBookSearch] = useState("");
  const [items, setItems] = useState([{ book_id: "", quantity: 1 }]);
  const [currency, setCurrency] = useState("UGX");
  const [shippingId, setShippingId] = useState("");
  const [billingId, setBillingId] = useState("");
  const [shippingFee, setShippingFee] = useState("0.00");
  const [discount, setDiscount] = useState("0.00");
  const [customerNotes, setCustomerNotes] = useState("");
  const [adminNotes, setAdminNotes] = useState("");
  const [loadError, setLoadError] = useState("");

  useEffect(() => {
    let active = true;
    getAdminBooks().then((data) => { if (active) setBooks(data); })
      .catch((failure) => { if (active) setLoadError(failure.message); });
    return () => { active = false; };
  }, []);
  useEffect(() => {
    let active = true;
    const timer = setTimeout(() => {
      listCustomers({ search: customerSearch, status: "active", page: customerPage, perPage: 100 })
        .then((data) => { if (active) setCustomers(data); })
        .catch((failure) => { if (active) setLoadError(failure.message); });
    }, customerSearch ? 250 : 0);
    return () => { active = false; clearTimeout(timer); };
  }, [customerSearch, customerPage]);
  useEffect(() => {
    if (!customerId) { setCustomer(null); return undefined; }
    let active = true;
    getCustomer(customerId).then((data) => {
      if (active) {
        setCustomer(data);
        setShippingId(String(data.addresses.find((address) => address.is_default_shipping)?.id ?? data.addresses[0]?.id ?? ""));
        setBillingId(String(data.addresses.find((address) => address.is_default_billing)?.id ?? data.addresses[0]?.id ?? ""));
      }
    }).catch((failure) => { if (active) setLoadError(failure.message); });
    return () => { active = false; };
  }, [customerId]);

  const availableBooks = (books ?? []).filter((book) => book.is_active && book.stock_quantity > 0);
  const matchingBooks = availableBooks.filter((book) =>
    `${book.title_en} ${book.title_ti} ${book.author_en} ${book.author_ti}`.toLowerCase().includes(bookSearch.toLowerCase()));
  const subtotal = items.reduce((sum, item) => {
    const book = availableBooks.find((entry) => entry.id === Number(item.book_id));
    return sum + (book ? Number(book[currency === "UGX" ? "price_ugx" : "price_usd"]) * Number(item.quantity || 0) : 0);
  }, 0);
  const estimatedTotal = subtotal + Number(shippingFee || 0) - Number(discount || 0);
  const updateItem = (index, key, value) => setItems((current) => current.map((item, at) => at === index ? { ...item, [key]: value } : item));

  function submit(event) {
    event.preventDefault();
    setLoadError("");
    if (!customer?.email_verified || customer.status !== "active" || !customer.addresses.length) {
      setLoadError("Select an active, verified customer with shipping and billing addresses."); return;
    }
    if (items.some((item) => !item.book_id || !Number.isInteger(Number(item.quantity)) || Number(item.quantity) < 1)) {
      setLoadError("Select a book and valid quantity for every line."); return;
    }
    if (new Set(items.map((item) => item.book_id)).size !== items.length) {
      setLoadError("Each book can only appear once."); return;
    }
    if (items.some((item) => Number(item.quantity) > availableBooks.find((book) => book.id === Number(item.book_id))?.stock_quantity)) {
      setLoadError("An item exceeds available stock."); return;
    }
    if (estimatedTotal < 0) { setLoadError("Discount cannot exceed subtotal plus shipping."); return; }
    onCreated({ customer_id: Number(customerId), shipping_address_id: Number(shippingId),
      billing_address_id: Number(billingId), currency,
      items: items.map((item) => ({ book_id: Number(item.book_id), quantity: Number(item.quantity) })),
      shipping_fee: shippingFee, discount_amount: discount,
      customer_notes: customerNotes.trim() || null, administrator_notes: adminNotes.trim() || null });
  }

  return <form className="order-management" onSubmit={submit}>
    <div className="order-heading"><h2>Create order</h2><button type="button" onClick={onCancel} disabled={busy}>Back to orders</button></div>
    <p>New orders start pending. Inventory is deducted only when you confirm the order.</p>
    {(error || loadError) && <p role="alert" className="order-error">{error || loadError}</p>}
    <div className="order-card"><h3>Customer and addresses</h3>
      <div className="order-form-grid">
        <label>Find customer<input type="search" value={customerSearch} onChange={(event) => { setCustomerSearch(event.target.value); setCustomerPage(1); }} /></label>
        <label>Customer<select required value={customerId} onChange={(event) => setCustomerId(event.target.value)}>
          <option value="">Select customer</option>
          {customers?.items.map((entry) => <option key={entry.id} value={entry.id}>{customerName(entry)} · {entry.email_verified ? "verified" : "unverified"}</option>)}
        </select></label>
      </div>
      {customers && <div className="order-actions"><button type="button" disabled={customerPage === 1} onClick={() => setCustomerPage((page) => page - 1)}>Previous customers</button>
        <span>Page {customers.page} of {Math.max(1, Math.ceil(customers.total / customers.per_page))}</span>
        <button type="button" disabled={customerPage * customers.per_page >= customers.total} onClick={() => setCustomerPage((page) => page + 1)}>Next customers</button></div>}
      {customer && <>{!customer.email_verified && <p className="order-error">This customer must verify their email before an order can be created.</p>}
        {!customer.addresses.length && <p className="order-error">Add addresses in Customer Management first.</p>}
        <div className="order-form-grid"><label>Shipping address<select required value={shippingId} onChange={(event) => setShippingId(event.target.value)}>
          <option value="">Select address</option>{customer.addresses.map((address) => <option key={address.id} value={address.id}>{addressLabel(address)}</option>)}
        </select></label><label>Billing address<select required value={billingId} onChange={(event) => setBillingId(event.target.value)}>
          <option value="">Select address</option>{customer.addresses.map((address) => <option key={address.id} value={address.id}>{addressLabel(address)}</option>)}
        </select></label></div></>}
    </div>
    <div className="order-card"><h3>Books</h3>
      <div className="order-form-grid"><label>Search available books<input type="search" value={bookSearch} onChange={(event) => setBookSearch(event.target.value)} /></label>
        <label>Currency<select value={currency} onChange={(event) => setCurrency(event.target.value)}><option>UGX</option><option>USD</option></select></label></div>
      {books === null && !loadError && <p role="status">Loading books…</p>}
      {items.map((item, index) => {
        const book = availableBooks.find((entry) => entry.id === Number(item.book_id));
        return <div className="order-item-entry" key={index}>
          <label>Book<select required value={item.book_id} onChange={(event) => updateItem(index, "book_id", event.target.value)}>
            <option value="">Select book</option>
            {availableBooks.filter((entry) => matchingBooks.includes(entry) || entry.id === Number(item.book_id))
              .map((entry) => <option key={entry.id} value={entry.id} disabled={items.some((line, at) => at !== index && Number(line.book_id) === entry.id)}>
                {entry.title_en} / {entry.title_ti} · {entry.stock_quantity} available
              </option>)}
          </select></label>
          <label>Quantity<input required type="number" min="1" max={book?.stock_quantity ?? undefined} step="1" value={item.quantity}
            onChange={(event) => updateItem(index, "quantity", event.target.value)} /></label>
          <span>{book ? money(Number(book[currency === "UGX" ? "price_ugx" : "price_usd"]) * Number(item.quantity || 0), currency) : "Select a book"}</span>
          <button type="button" disabled={items.length === 1} onClick={() => setItems((current) => current.filter((_, at) => at !== index))}>Remove</button>
        </div>;
      })}
      <button type="button" onClick={() => setItems((current) => [...current, { book_id: "", quantity: 1 }])}>Add book</button>
    </div>
    <div className="order-card"><h3>Amounts and notes</h3><div className="order-form-grid">
      <label>Shipping fee<input type="number" min="0" step="0.01" required value={shippingFee} onChange={(event) => setShippingFee(event.target.value)} /></label>
      <label>Discount amount<input type="number" min="0" step="0.01" required value={discount} onChange={(event) => setDiscount(event.target.value)} /></label>
      <label>Customer notes<textarea maxLength="5000" value={customerNotes} onChange={(event) => setCustomerNotes(event.target.value)} /></label>
      <label>Administrator notes<textarea maxLength="5000" value={adminNotes} onChange={(event) => setAdminNotes(event.target.value)} /></label>
    </div><p><strong>Estimated subtotal:</strong> {money(subtotal, currency)} · <strong>Estimated total:</strong> {money(estimatedTotal, currency)}</p>
      <p>The server calculates final prices and totals when the order is saved.</p></div>
    <div className="order-actions"><button type="submit" disabled={busy || !books || !customer}>{busy ? "Saving…" : "Create pending order"}</button></div>
  </form>;
}

function OrderDetails({ order, addresses, busy, error, notice, onBack, onUpdate, onStatus }) {
  const [draft, setDraft] = useState(() => ({
    shipping_fee: String(order.shipping_fee), discount_amount: String(order.discount_amount),
    customer_notes: order.customer_notes ?? "", administrator_notes: order.administrator_notes ?? "",
    shipping_address_id: "", billing_address_id: "",
  }));
  const pending = order.status === "pending";
  const set = (key, value) => setDraft((current) => ({ ...current, [key]: value }));
  function save(event) {
    event.preventDefault();
    const changes = {};
    for (const key of ["administrator_notes", "customer_notes"]) {
      const value = draft[key].trim() || null;
      if (value !== order[key]) changes[key] = value;
    }
    if (pending) {
      for (const key of ["shipping_fee", "discount_amount"]) {
        if (Number(draft[key]) !== Number(order[key])) changes[key] = draft[key];
      }
      for (const key of ["shipping_address_id", "billing_address_id"]) {
        if (draft[key]) changes[key] = Number(draft[key]);
      }
    }
    if (Object.keys(changes).length) onUpdate(changes);
  }
  return <section className="order-management">
    <div className="order-heading"><h2>Order {order.order_number}</h2><button onClick={onBack}>Back to orders</button></div>
    <p>Created {displayDate(order.created_at)} · Updated {displayDate(order.updated_at)}</p>
    {notice && <p role="status" className="order-success">{notice}</p>}
    {error && <p role="alert" className="order-error">{error}</p>}
    <div className="order-overview"><div className="order-card"><h3>Customer</h3><p>{order.customer_name}<br />{order.customer_email}<br />{order.customer_phone || "No phone"}</p></div>
      <AddressBlock title="Shipping address snapshot" address={order.shipping_address} />
      <AddressBlock title="Billing address snapshot" address={order.billing_address} /></div>
    <div className="order-card"><h3>Ordered books</h3><div className="admin-books-scroll"><table className="admin-books-table"><thead><tr>
      <th>Book</th><th>Author</th><th>Format</th><th>Quantity</th><th>Unit price</th><th>Line subtotal</th>
    </tr></thead><tbody>{order.items.map((item) => <tr key={item.id}>
      <td>{item.book_title}<br /><span>{item.book_title_ti}</span></td><td>{item.author}<br /><span>{item.author_ti}</span></td>
      <td>{item.book_format}</td><td>{item.quantity}</td><td>{money(item.unit_price, item.currency)}</td>
      <td>{money(item.line_subtotal, item.currency)}</td></tr>)}</tbody></table></div>
      <div className="order-totals"><p>Subtotal: {money(order.subtotal, order.currency)}</p><p>Shipping: {money(order.shipping_fee, order.currency)}</p>
        <p>Discount: {money(order.discount_amount, order.currency)}</p><strong>Total: {money(order.total_amount, order.currency)}</strong></div></div>
    <div className="order-card"><h3>State</h3><p>Order: <strong>{statusLabels[order.status]}</strong> · Payment: <strong>{paymentLabels[order.payment_status]}</strong>
      · Fulfillment: <strong>{statusLabels[order.fulfillment_status]}</strong></p>
      <p>Inventory: {order.inventory_deducted ? "Deducted" : "Not deducted"} · <Link to={`/adminmeadi/payments?order_id=${order.id}`}>Manage payments</Link></p>
      <div className="order-actions">{nextStatuses[order.status].map((status) => <button key={status} type="button" disabled={busy}
        onClick={() => { if (status !== "cancelled" || window.confirm("Cancel this order? Previously deducted stock will be restored.")) onStatus(status); }}>
        {status === "cancelled" ? "Cancel order" : `Mark ${statusLabels[status]}`}</button>)}</div>
    </div>
    <form className="order-card" onSubmit={save}><h3>Order information</h3>
      <div className="order-form-grid">
        {pending && <><label>Shipping fee<input type="number" min="0" step="0.01" required value={draft.shipping_fee} onChange={(event) => set("shipping_fee", event.target.value)} /></label>
          <label>Discount amount<input type="number" min="0" step="0.01" required value={draft.discount_amount} onChange={(event) => set("discount_amount", event.target.value)} /></label>
          <label>Replace shipping snapshot<select value={draft.shipping_address_id} onChange={(event) => set("shipping_address_id", event.target.value)}>
            <option value="">Keep existing</option>{addresses.map((address) => <option key={address.id} value={address.id}>{addressLabel(address)}</option>)}</select></label>
          <label>Replace billing snapshot<select value={draft.billing_address_id} onChange={(event) => set("billing_address_id", event.target.value)}>
            <option value="">Keep existing</option>{addresses.map((address) => <option key={address.id} value={address.id}>{addressLabel(address)}</option>)}</select></label>
          <label>Customer notes<textarea maxLength="5000" value={draft.customer_notes} onChange={(event) => set("customer_notes", event.target.value)} /></label></>}
        <label>Administrator notes<textarea maxLength="5000" value={draft.administrator_notes} onChange={(event) => set("administrator_notes", event.target.value)} /></label>
      </div>
      {!pending && <p>Customer notes: {order.customer_notes || "None"}</p>}
      <div className="order-actions"><button type="submit" disabled={busy}>{busy ? "Saving…" : "Save changes"}</button></div>
    </form>
  </section>;
}

export default function Orders() {
  const { orderId } = useParams();
  const navigate = useNavigate();
  const [creating, setCreating] = useState(false);
  const [filters, setFilters] = useState({ search: "", status: "", paymentStatus: "", dateFrom: "", dateTo: "", customerId: "", page: 1 });
  const [page, setPage] = useState(null);
  const [detail, setDetail] = useState(null);
  const [addresses, setAddresses] = useState([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [revision, setRevision] = useState(0);
  const submitting = useRef(false);
  const refresh = () => setRevision((value) => value + 1);

  useEffect(() => {
    if (orderId || creating) return undefined;
    let active = true;
    setLoading(true); setError("");
    const timer = setTimeout(() => {
      listOrders(filters).then((data) => { if (active) setPage(data); })
        .catch((failure) => { if (active) setError(failure.message); })
        .finally(() => { if (active) setLoading(false); });
    }, filters.search ? 250 : 0);
    return () => { active = false; clearTimeout(timer); };
  }, [filters, revision, orderId, creating]);
  useEffect(() => {
    if (!orderId) return undefined;
    let active = true;
    setLoading(true); setError("");
    getOrder(orderId).then(async (data) => {
      if (!active) return;
      setDetail(data);
      try { const customer = await getCustomer(data.customer_id); if (active) setAddresses(customer.addresses); }
      catch { if (active) setAddresses([]); }
    }).catch((failure) => { if (active) setError(failure.message); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [orderId, revision]);

  async function perform(operation, message, after) {
    if (submitting.current) return;
    submitting.current = true;
    setBusy(true); setError(""); setNotice("");
    try {
      const result = await operation();
      if (result?.id) setDetail(result);
      setNotice(message);
      if (after === "created") { setCreating(false); navigate(`/adminmeadi/orders/${result.id}`); }
      else refresh();
    } catch (failure) { setError(failure.message); }
    finally { submitting.current = false; setBusy(false); }
  }
  const changeFilter = (key, value) => setFilters((current) => ({ ...current, [key]: value, page: 1 }));
  const back = () => { setCreating(false); setDetail(null); setError(""); setNotice(""); navigate("/adminmeadi/orders"); refresh(); };
  if (creating && !orderId) return <OrderCreation onCreated={(data) => perform(() => createOrder(data), "Order created in pending status.", "created")}
    onCancel={back} busy={busy} error={error} />;
  if (orderId) return <>{loading && <p role="status">Loading order…</p>}
    {error && !detail && <p role="alert" className="order-error">{error} <button onClick={refresh}>Retry</button></p>}
    {detail && String(detail.id) === orderId && <OrderDetails key={`${detail.id}-${detail.updated_at}`} order={detail} addresses={addresses} busy={busy}
      error={error} notice={notice} onBack={back}
      onUpdate={(changes) => perform(() => updateOrder(detail.id, changes), "Order updated.")}
      onStatus={(status) => perform(() => changeOrderStatus(detail.id, status), `Order marked ${statusLabels[status]}.`)} />}</>;
  return <section className="order-management">
    <div className="order-heading"><h2>Orders</h2><button onClick={() => { setCreating(true); setError(""); setNotice(""); }}>Create order</button></div>
    {notice && <p role="status" className="order-success">{notice}</p>}
    {page && <div className="order-overview">{[
      ["Total orders", page.overview.total], ["Pending", page.overview.pending], ["Confirmed", page.overview.confirmed],
      ["Processing", page.overview.processing], ["Shipped", page.overview.shipped],
      ["Delivered", page.overview.delivered], ["Cancelled", page.overview.cancelled],
      ["Order value · UGX", money(page.overview.total_value_ugx, "UGX")],
      ["Order value · USD", money(page.overview.total_value_usd, "USD")],
    ].map(([label, value]) => <div className="order-card" key={label}><span>{label}</span><strong>{value}</strong></div>)}</div>}
    <div className="order-card order-filters">
      <label>Search number or customer<input type="search" value={filters.search} onChange={(event) => changeFilter("search", event.target.value)} /></label>
      <label>Order status<select value={filters.status} onChange={(event) => changeFilter("status", event.target.value)}><option value="">All</option>
        {Object.entries(statusLabels).map(([key, label]) => <option value={key} key={key}>{label}</option>)}</select></label>
      <label>Payment status<select value={filters.paymentStatus} onChange={(event) => changeFilter("paymentStatus", event.target.value)}><option value="">All</option>
        {Object.entries(paymentLabels).map(([key, label]) => <option value={key} key={key}>{label}</option>)}</select></label>
      <label>Customer ID<input type="number" min="1" step="1" value={filters.customerId} onChange={(event) => changeFilter("customerId", event.target.value)} /></label>
      <label>From date<input type="date" value={filters.dateFrom} onChange={(event) => changeFilter("dateFrom", event.target.value)} /></label>
      <label>Through date<input type="date" value={filters.dateTo} min={filters.dateFrom || undefined} onChange={(event) => changeFilter("dateTo", event.target.value)} /></label>
    </div>
    {loading && <p role="status">Loading orders…</p>}
    {error && <p role="alert" className="order-error">{error} <button onClick={refresh}>Retry</button></p>}
    {page && !loading && (page.items.length ? <><div className="admin-books-scroll"><table className="admin-books-table"><thead><tr>
      <th>Order number</th><th>Customer</th><th>Created</th><th>Items</th><th>Total</th><th>Currency</th><th>Order status</th><th>Payment</th><th>Action</th>
    </tr></thead><tbody>{page.items.map((order) => <tr key={order.id}>
      <td>{order.order_number}</td><td>{order.customer_name}</td><td>{displayDate(order.created_at)}</td>
      <td>{order.item_count}</td><td>{money(order.total_amount, order.currency)}</td><td>{order.currency}</td>
      <td>{statusLabels[order.status]}</td><td>{paymentLabels[order.payment_status]}</td>
      <td><button type="button" onClick={() => { setNotice(""); navigate(`/adminmeadi/orders/${order.id}`); }}>View details</button></td>
    </tr>)}</tbody></table></div><div className="order-actions order-pages"><span>Page {page.page} of {Math.max(1, Math.ceil(page.total / page.per_page))} · {page.total} orders</span>
      <button disabled={filters.page === 1} onClick={() => setFilters((current) => ({ ...current, page: current.page - 1 }))}>Previous</button>
      <button disabled={page.page * page.per_page >= page.total} onClick={() => setFilters((current) => ({ ...current, page: current.page + 1 }))}>Next</button>
    </div></> : <p className="order-card">No orders match these filters.</p>)}
  </section>;
}
