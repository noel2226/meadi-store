import { useEffect, useRef, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import { listOrders } from "../../services/orderService.js";
import {
  changePaymentStatus, changeRefundStatus, getPayment, listPaymentMethods, listPayments,
  paymentStats, recordPayment, recordRefund, verifyPayment, verifyRefund, orderPaymentTotals,
} from "../../services/paymentService.js";
import "./Orders.css";
import "./Payments.css";

const paymentStatusLabels = { pending: "Pending", processing: "Processing", paid: "Paid",
  failed: "Failed", cancelled: "Cancelled", partially_refunded: "Partially refunded", refunded: "Refunded" };
const fmt = (value, currency) => `${currency} ${Number(value).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
const date = (value) => value ? new Date(value).toLocaleString() : "Not yet";

function PaymentCreation({ methods, onSave, onCancel, busy, error, initialOrderId }) {
  const [orders, setOrders] = useState(null);
  const [search, setSearch] = useState("");
  const [orderPage, setOrderPage] = useState(1);
  const [orderId, setOrderId] = useState(initialOrderId || "");
  const [totals, setTotals] = useState(null);
  const [methodId, setMethodId] = useState("");
  const [amount, setAmount] = useState("");
  const [reference, setReference] = useState("");
  const [notes, setNotes] = useState("");
  const [loadError, setLoadError] = useState("");

  useEffect(() => {
    let active = true;
    const timer = setTimeout(() => listOrders({ search, page: orderPage, perPage: 100 })
      .then((data) => { if (active) setOrders(data); })
      .catch((failure) => { if (active) setLoadError(failure.message); }), search ? 250 : 0);
    return () => { active = false; clearTimeout(timer); };
  }, [search, orderPage]);
  useEffect(() => {
    if (!orderId) { setTotals(null); return undefined; }
    let active = true;
    orderPaymentTotals(orderId).then((data) => { if (active) setTotals(data); })
      .catch((failure) => { if (active) setLoadError(failure.message); });
    return () => { active = false; };
  }, [orderId]);

  function submit(event) {
    event.preventDefault(); setLoadError("");
    if (!totals || Number(amount) <= 0 || Number(amount) > Number(totals.outstanding)) {
      setLoadError("Enter an amount greater than zero and no more than the outstanding balance."); return;
    }
    onSave({ order_id: Number(orderId), method_id: Number(methodId), amount,
      currency: totals.currency, provider_transaction_reference: reference.trim() || null,
      notes: notes.trim() || null });
  }

  return <form className="order-management payment-management" onSubmit={submit}>
    <div className="order-heading"><h2>Record manual payment</h2><button type="button" onClick={onCancel} disabled={busy}>Back to payments</button></div>
    <p>This records an unverified payment attempt. No provider is charged. Verify the actual receipt before marking it paid.</p>
    {(error || loadError) && <p role="alert" className="order-error">{error || loadError}</p>}
    <div className="order-card"><h3>Order</h3><div className="order-form-grid">
      <label>Find order<input type="search" value={search} onChange={(event) => { setSearch(event.target.value); setOrderPage(1); }} /></label>
      <label>Select order<select required value={orderId} onChange={(event) => { setOrderId(event.target.value); setTotals(null); }}>
        <option value="">Select order</option>
        {initialOrderId && !orders?.items.some((order) => String(order.id) === initialOrderId) &&
          <option value={initialOrderId}>Order #{initialOrderId}</option>}
        {orders?.items.filter((order) => order.status !== "cancelled").map((order) =>
          <option key={order.id} value={order.id}>{order.order_number} · {order.customer_name} · {fmt(order.total_amount, order.currency)}</option>)}
      </select></label></div>
      {orders && <div className="order-actions"><button type="button" disabled={orderPage === 1} onClick={() => setOrderPage((page) => page - 1)}>Previous orders</button>
        <span>Page {orders.page} of {Math.max(1, Math.ceil(orders.total / orders.per_page))}</span>
        <button type="button" disabled={orderPage * orders.per_page >= orders.total} onClick={() => setOrderPage((page) => page + 1)}>Next orders</button></div>}
      {orders?.items.length === 0 && <p>No orders match this search. <Link to="/adminmeadi/orders">View orders</Link></p>}
      {totals && <p>Order total: {fmt(totals.order_total, totals.currency)} · Net paid: {fmt(totals.net_paid, totals.currency)} · Outstanding: <strong>{fmt(totals.outstanding, totals.currency)}</strong></p>}
    </div>
    <div className="order-card"><h3>Payment record</h3><div className="order-form-grid">
      <label>Method<select required value={methodId} onChange={(event) => setMethodId(event.target.value)}><option value="">Select method</option>
        {methods.filter((method) => method.is_enabled).map((method) => <option key={method.id} value={method.id}>{method.name}</option>)}</select></label>
      <label>Amount {totals?.currency || ""}<input required type="number" min="0.01" step="0.01" max={totals?.outstanding || undefined}
        value={amount} onChange={(event) => setAmount(event.target.value)} /></label>
      <label>Transaction reference (if already available)<input maxLength="120" value={reference} onChange={(event) => setReference(event.target.value)} /></label>
      <label>Notes<textarea maxLength="5000" value={notes} onChange={(event) => setNotes(event.target.value)} /></label>
    </div></div>
    {!methods.some((method) => method.is_enabled) && <p className="order-error">No payment method is enabled. <Link to="/adminmeadi/payment-methods">Manage methods</Link></p>}
    <button type="submit" disabled={busy || !totals || Number(totals.outstanding) <= 0 || !methods.some((method) => method.is_enabled)}>{busy ? "Recording…" : "Record pending payment"}</button>
  </form>;
}

function RefundEntry({ refund, external, busy, onVerify, onChange }) {
  const [reference, setReference] = useState(refund.provider_refund_reference ?? "");
  const [notes, setNotes] = useState("");
  const [reason, setReason] = useState("");
  return <div className="payment-refund"><p><strong>{refund.reference}</strong> · {fmt(refund.amount, refund.currency)} · {refund.status} · {date(refund.created_at)}</p>
    <p>Reason: {refund.reason}</p>
    {refund.provider_refund_reference && <p>Refund transaction: {refund.provider_refund_reference}</p>}
    {refund.verification_notes && <p>Verification: {refund.verification_notes}</p>}
    {refund.status === "pending" && <div className="payment-action-form">
      <div className="order-form-grid"><label>Refund transaction reference<input required={external} maxLength="120" value={reference} onChange={(event) => setReference(event.target.value)} /></label>
        <label>Verification evidence<textarea required minLength="8" maxLength="2000" value={notes} onChange={(event) => setNotes(event.target.value)} /></label></div>
      <div className="order-actions"><button disabled={busy || (external && !reference.trim()) || notes.trim().length < 8} type="button"
        onClick={() => onVerify(refund.id, { provider_refund_reference: reference.trim() || null, verification_notes: notes.trim() })}>Verify completed refund</button></div>
      <label>Reason to fail or cancel<input minLength="3" maxLength="2000" value={reason} onChange={(event) => setReason(event.target.value)} /></label>
      <div className="order-actions"><button type="button" disabled={busy || reason.trim().length < 3} onClick={() => onChange(refund.id, { status: "failed", reason: reason.trim() })}>Mark failed</button>
        <button type="button" disabled={busy || reason.trim().length < 3} onClick={() => onChange(refund.id, { status: "cancelled", reason: reason.trim() })}>Cancel refund</button></div>
    </div>}
  </div>;
}

function PaymentDetails({ payment, methods, busy, error, notice, onBack, onVerify, onStatus, onRefund, onVerifyRefund, onRefundStatus }) {
  const [verification, setVerification] = useState("");
  const [transaction, setTransaction] = useState(payment.provider_transaction_reference ?? "");
  const [statusReason, setStatusReason] = useState("");
  const [refundAmount, setRefundAmount] = useState("");
  const [refundReason, setRefundReason] = useState("");
  const [refundReference, setRefundReference] = useState("");
  const method = methods.find((entry) => entry.id === payment.method_id);
  const external = method?.method_type !== "cash_on_delivery";
  const canVerify = ["pending", "processing"].includes(payment.status);
  const canRefund = ["paid", "partially_refunded"].includes(payment.status) && Number(payment.refundable_amount) > 0;

  return <section className="order-management payment-management">
    <div className="order-heading"><h2>Payment {payment.reference}</h2><button onClick={onBack}>Back to payments</button></div>
    {notice && <p role="status" className="order-success">{notice}</p>}
    {error && <p role="alert" className="order-error">{error}</p>}
    <div className="payment-grid"><div className="order-card"><h3>Transaction</h3>
      <p><strong>{fmt(payment.amount, payment.currency)}</strong> · {paymentStatusLabels[payment.status]}</p>
      <p>Method: {payment.method_name} · Source: {payment.source}</p>
      <p>Transaction reference: {payment.provider_transaction_reference || "Not recorded"}</p>
      <p>Recorded: {date(payment.created_at)} · Verified: {date(payment.verified_at)} · Paid: {date(payment.paid_at)}</p>
      <p>Notes: {payment.notes || "None"}</p><p>Verification: {payment.verification_notes || "Not verified"}</p>
      <p>Recorded by administrator #{payment.recorded_by ?? "unknown"}; verified by #{payment.verified_by ?? "not yet"}</p>
    </div><div className="order-card"><h3>Related order</h3>
      <p><Link to={`/adminmeadi/orders/${payment.order_id}`}>{payment.order_number}</Link> · {payment.customer_name}</p>
      <p>{payment.customer_email}<br />{payment.customer_phone || "No phone"}</p><p>Order total: {fmt(payment.order_total, payment.currency)}</p>
      <p>Outstanding: {fmt(payment.order_balance, payment.currency)}</p>
      <p>Order payment status: {payment.order_payment_status.replaceAll("_", " ")}</p>
    </div></div>
    {canVerify && <div className="order-card"><h3>Verify manual payment</h3>
      <p>Confirm the funds or receipt outside Meadi before recording this payment as paid.</p>
      <div className="order-form-grid"><label>Transaction reference<input required={external} maxLength="120" value={transaction} onChange={(event) => setTransaction(event.target.value)} /></label>
        <label>Verification evidence<textarea required minLength="8" maxLength="2000" value={verification} onChange={(event) => setVerification(event.target.value)} /></label></div>
      <div className="order-actions"><button type="button" disabled={busy || (external && !transaction.trim()) || verification.trim().length < 8}
        onClick={() => onVerify({ verification_notes: verification.trim(), provider_transaction_reference: transaction.trim() || null })}>Mark verified and paid</button></div>
      <label>Reason for status change<input minLength="3" maxLength="2000" value={statusReason} onChange={(event) => setStatusReason(event.target.value)} /></label>
      <div className="order-actions">
        {payment.status === "pending" && <button type="button" disabled={busy || statusReason.trim().length < 3} onClick={() => onStatus({ status: "processing", reason: statusReason.trim() })}>Mark processing</button>}
        <button type="button" disabled={busy || statusReason.trim().length < 3} onClick={() => onStatus({ status: "failed", reason: statusReason.trim() })}>Mark failed</button>
        <button type="button" disabled={busy || statusReason.trim().length < 3} onClick={() => onStatus({ status: "cancelled", reason: statusReason.trim() })}>Cancel payment</button>
      </div>
    </div>}
    <div className="order-card"><h3>Refunds</h3><p>Available to refund: {fmt(payment.refundable_amount, payment.currency)}</p>
      {canRefund && <form onSubmit={(event) => { event.preventDefault(); onRefund({ amount: refundAmount, currency: payment.currency,
        reason: refundReason.trim(), provider_refund_reference: refundReference.trim() || null }); }}>
        <p>Recording a refund does not send money. Verify its completion after the actual refund is made.</p>
        <div className="order-form-grid"><label>Amount<input required type="number" min="0.01" step="0.01" max={payment.refundable_amount}
          value={refundAmount} onChange={(event) => setRefundAmount(event.target.value)} /></label>
          <label>Reason<input required minLength="3" maxLength="2000" value={refundReason} onChange={(event) => setRefundReason(event.target.value)} /></label>
          <label>Refund transaction reference (if available)<input maxLength="120" value={refundReference} onChange={(event) => setRefundReference(event.target.value)} /></label></div>
        <button type="submit" disabled={busy || Number(refundAmount) <= 0 || Number(refundAmount) > Number(payment.refundable_amount)}>{busy ? "Recording…" : "Record pending refund"}</button>
      </form>}
      {payment.refunds.length ? payment.refunds.map((refund) => <RefundEntry key={`${refund.id}-${refund.status}`} refund={refund} external={external} busy={busy}
        onVerify={onVerifyRefund} onChange={onRefundStatus} />) : <p>No refunds recorded.</p>}
    </div>
    <div className="order-card"><h3>Status history</h3><ol className="payment-history">{payment.history.map((item) =>
      <li key={item.id}>{date(item.created_at)} · {item.previous_status || "New"} → {paymentStatusLabels[item.new_status]}
        {item.reason ? ` · ${item.reason}` : ""} · Administrator #{item.changed_by}</li>)}</ol></div>
  </section>;
}

export default function Payments() {
  const { paymentId } = useParams();
  const location = useLocation();
  const navigate = useNavigate();
  const initialOrderId = new URLSearchParams(location.search).get("order_id") || "";
  const [creating, setCreating] = useState(false);
  const [filters, setFilters] = useState({ search: "", orderId: initialOrderId, status: "", methodId: "", currency: "", dateFrom: "", dateTo: "", page: 1 });
  const [methods, setMethods] = useState([]);
  const [stats, setStats] = useState(null);
  const [page, setPage] = useState(null);
  const [detail, setDetail] = useState(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [revision, setRevision] = useState(0);
  const submitting = useRef(false);
  const refresh = () => setRevision((value) => value + 1);

  useEffect(() => { setFilters((current) => ({ ...current, orderId: initialOrderId, page: 1 })); }, [initialOrderId]);
  useEffect(() => {
    let active = true;
    Promise.all([listPaymentMethods(), paymentStats()]).then(([methodsData, statsData]) => {
      if (active) { setMethods(methodsData); setStats(statsData); }
    }).catch((failure) => { if (active) setError(failure.message); });
    return () => { active = false; };
  }, [revision]);
  useEffect(() => {
    if (paymentId || creating) return undefined;
    let active = true; setLoading(true); setError("");
    const timer = setTimeout(() => listPayments(filters).then((data) => { if (active) setPage(data); })
      .catch((failure) => { if (active) setError(failure.message); })
      .finally(() => { if (active) setLoading(false); }), filters.search ? 250 : 0);
    return () => { active = false; clearTimeout(timer); };
  }, [filters, revision, paymentId, creating]);
  useEffect(() => {
    if (!paymentId) return undefined;
    let active = true; setLoading(true); setError("");
    getPayment(paymentId).then((data) => { if (active) setDetail(data); })
      .catch((failure) => { if (active) setError(failure.message); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [paymentId, revision]);

  async function perform(action, message, created = false) {
    if (submitting.current) return;
    submitting.current = true; setBusy(true); setError(""); setNotice("");
    try {
      const result = await action();
      setNotice(message);
      if (created) { setCreating(false); navigate(`/adminmeadi/payments/${result.id}`); }
      else refresh();
    } catch (failure) { setError(failure.message); }
    finally { submitting.current = false; setBusy(false); }
  }
  const back = () => { setCreating(false); setDetail(null); setError(""); setNotice(""); navigate("/adminmeadi/payments"); refresh(); };
  const filter = (key, value) => setFilters((current) => ({ ...current, [key]: value, page: 1 }));
  if (creating && !paymentId) return <PaymentCreation methods={methods} initialOrderId={filters.orderId} busy={busy} error={error}
    onCancel={back} onSave={(data) => perform(() => recordPayment(data), "Manual payment recorded as pending.", true)} />;
  if (paymentId) return <>{loading && <p role="status">Loading payment…</p>}
    {error && !detail && <p role="alert" className="order-error">{error} <button onClick={refresh}>Retry</button></p>}
    {detail && String(detail.id) === paymentId && <PaymentDetails key={`${detail.id}-${detail.updated_at}-${detail.refunds.length}-${detail.refunds.at(-1)?.updated_at ?? ""}`} payment={detail}
      methods={methods} busy={busy} error={error} notice={notice} onBack={back}
      onVerify={(data) => perform(() => verifyPayment(detail.id, data), "Manual payment verified.")}
      onStatus={(data) => perform(() => changePaymentStatus(detail.id, data), `Payment marked ${data.status}.`)}
      onRefund={(data) => perform(() => recordRefund(detail.id, data), "Refund recorded as pending.")}
      onVerifyRefund={(id, data) => perform(() => verifyRefund(id, data), "Refund verified as completed.")}
      onRefundStatus={(id, data) => perform(() => changeRefundStatus(id, data), `Refund marked ${data.status}.`)} />}</>;
  return <section className="order-management payment-management">
    <div className="order-heading"><h2>Payments</h2><button type="button" onClick={() => { setCreating(true); setError(""); setNotice(""); }}>Record manual payment</button></div>
    <p>Records and verification only. No payment gateway or external refund is called.</p>
    {notice && <p role="status" className="order-success">{notice}</p>}
    {stats && <div className="payment-statistics">{[
      ["Total payments", stats.total_payments], ["Pending or processing", stats.pending_payments],
      ["Failed", stats.failed_payments], ["Paid · UGX", fmt(stats.total_paid_ugx, "UGX")],
      ["Paid · USD", fmt(stats.total_paid_usd, "USD")],
      ["Refunded · UGX", fmt(stats.refunded_ugx, "UGX")], ["Refunded · USD", fmt(stats.refunded_usd, "USD")],
    ].map(([label, value]) => <div key={label} className="order-card"><span>{label}</span><strong>{value}</strong></div>)}</div>}
    <div className="order-card payment-filters"><label>Search reference, order, customer<input type="search" value={filters.search} onChange={(event) => filter("search", event.target.value)} /></label>
      <label>Order ID<input type="number" min="1" value={filters.orderId} onChange={(event) => filter("orderId", event.target.value)} /></label>
      <label>Status<select value={filters.status} onChange={(event) => filter("status", event.target.value)}><option value="">All</option>
        {Object.entries(paymentStatusLabels).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></label>
      <label>Method<select value={filters.methodId} onChange={(event) => filter("methodId", event.target.value)}><option value="">All</option>
        {methods.map((method) => <option key={method.id} value={method.id}>{method.name}</option>)}</select></label>
      <label>Currency<select value={filters.currency} onChange={(event) => filter("currency", event.target.value)}><option value="">All</option><option>UGX</option><option>USD</option></select></label>
      <label>From date<input type="date" value={filters.dateFrom} onChange={(event) => filter("dateFrom", event.target.value)} /></label>
      <label>Through date<input type="date" min={filters.dateFrom || undefined} value={filters.dateTo} onChange={(event) => filter("dateTo", event.target.value)} /></label>
    </div>
    {loading && <p role="status">Loading payments…</p>}
    {error && <p role="alert" className="order-error">{error} <button onClick={refresh}>Retry</button></p>}
    {page && !loading && (page.items.length ? <><div className="admin-books-scroll"><table className="admin-books-table"><thead><tr>
      <th>Payment</th><th>Order</th><th>Customer</th><th>Method</th><th>Amount</th><th>Status</th><th>Transaction reference</th><th>Date</th><th>Action</th>
    </tr></thead><tbody>{page.items.map((payment) => <tr key={payment.id}>
      <td>{payment.reference}</td><td>{payment.order_number}</td><td>{payment.customer_name}</td><td>{payment.method_name}</td>
      <td>{fmt(payment.amount, payment.currency)}</td><td>{paymentStatusLabels[payment.status]}</td>
      <td>{payment.provider_transaction_reference || "—"}</td><td>{date(payment.created_at)}</td>
      <td><button onClick={() => { setNotice(""); navigate(`/adminmeadi/payments/${payment.id}`); }}>View details</button></td>
    </tr>)}</tbody></table></div><div className="order-actions order-pages"><span>Page {page.page} of {Math.max(1, Math.ceil(page.total / page.per_page))} · {page.total} payments</span>
      <button disabled={filters.page === 1} onClick={() => setFilters((current) => ({ ...current, page: current.page - 1 }))}>Previous</button>
      <button disabled={page.page * page.per_page >= page.total} onClick={() => setFilters((current) => ({ ...current, page: current.page + 1 }))}>Next</button>
    </div></> : <p className="order-card">No payments match these filters.</p>)}
  </section>;
}
