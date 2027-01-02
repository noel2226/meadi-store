import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { getDashboardSummary } from "../../services/dashboardService.js";
import { activityTrendMax, money, statusLabel } from "./dashboardView.js";
import "./Overview.css";

const when = (value) => value ? new Date(value).toLocaleString() : "—";
const count = (value) => Number(value || 0).toLocaleString();
const orderStatuses = ["pending", "confirmed", "processing", "ready_for_shipment", "shipped", "delivered", "cancelled"];
const paymentStatuses = ["paid", "pending", "processing", "failed", "partially_refunded", "refunded", "cancelled"];
const deliveryStatuses = ["pending", "preparing", "ready_for_pickup", "shipped", "in_transit", "out_for_delivery", "delivered", "failed", "returned", "cancelled"];

export function StatCard({ title, value, href, detail }) {
  return <article className="overview-stat"><span>{title}</span><strong>{value}</strong>{detail && <small>{detail}</small>}{href && <Link to={href}>Open section</Link>}</article>;
}

function StatusBadge({ status }) {
  return <span className={`overview-badge overview-badge-${status}`}>{statusLabel(status)}</span>;
}

function EmptyState({ children }) { return <p className="overview-empty">{children}</p>; }

function StatusCounts({ title, values, statuses, href }) {
  return <section className="overview-panel"><div className="overview-panel-heading"><h3>{title}</h3><Link to={href}>View all</Link></div>
    <div className="overview-status-grid">{statuses.map((status) => <div key={status}><span>{statusLabel(status)}</span><strong>{count(values[status])}</strong></div>)}</div>
  </section>;
}

function Trend({ days }) {
  const [currency, setCurrency] = useState("UGX");
  const max = activityTrendMax(days, currency);
  return <section className="overview-panel"><div className="overview-panel-heading"><h3>Sales and order activity</h3>
    <label>Chart currency <select value={currency} onChange={(event) => setCurrency(event.target.value)}><option value="UGX">UGX</option><option value="USD">USD</option></select></label></div>
    <p className="overview-note">Daily net received payments after completed refunds. Negative days appear in the figures below.</p>
    <div className="overview-trend" role="img" aria-label={`Daily net sales in ${currency}`}>
      {days.map((day) => <div key={day.date} className="overview-trend-day" title={`${day.date}: ${money(day.sales[currency], currency)}`}>
        <div className="overview-trend-track"><span style={{ height: `${Math.max(0, Number(day.sales[currency])) / max * 100}%` }} /></div>
        <small>{day.date.slice(5)}</small>
      </div>)}
    </div>
    <div className="admin-books-scroll"><table className="admin-books-table overview-table"><thead><tr><th>Date</th><th>Net sales UGX</th><th>Net sales USD</th><th>Orders</th></tr></thead>
      <tbody>{days.map((day) => <tr key={day.date}><td>{day.date}</td><td>{money(day.sales.UGX, "UGX")}</td><td>{money(day.sales.USD, "USD")}</td><td>{count(day.orders)}</td></tr>)}</tbody></table></div>
  </section>;
}

export default function Overview({ initialData = null, initialError = "" }) {
  const [days, setDays] = useState(7);
  const [data, setData] = useState(initialData);
  const [loading, setLoading] = useState(!initialData && !initialError);
  const [error, setError] = useState(initialError);
  const [retry, setRetry] = useState(0);
  useEffect(() => {
    let active = true;
    setLoading(true); setError("");
    getDashboardSummary(days).then((result) => { if (active) setData(result); })
      .catch((failure) => { if (active) setError(failure.message); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [days, retry]);
  return <section className="admin-overview" aria-label="Administration overview">
    <div className="overview-title"><div><h2>Overview</h2><p>Live bookstore operations and recent activity.</p></div>
      <div className="overview-title-actions"><label>Period <select value={days} onChange={(event) => setDays(Number(event.target.value))}><option value={7}>Last 7 days</option><option value={30}>Last 30 days</option></select></label>
        <button type="button" disabled={loading} onClick={() => setRetry((value) => value + 1)}>Refresh</button></div></div>
    {loading && <p role="status" className="overview-state">Loading dashboard…</p>}
    {error && <p role="alert" className="overview-state overview-error">{error} <button type="button" onClick={() => setRetry((value) => value + 1)}>Retry</button></p>}
    {!loading && !error && data && <>
      <div className="overview-stats">
        <StatCard title="Total books" value={count(data.books.total)} href="/adminmeadi/books" detail={`${count(data.books.active)} active`} />
        <StatCard title="Total customers" value={count(data.customers.total)} href="/adminmeadi/customers" />
        <StatCard title="Total orders" value={count(data.orders.total)} href="/adminmeadi/orders" />
        <StatCard title="Total sales" value={<><span>{money(data.sales.net_sales.UGX, "UGX")}</span><span>{money(data.sales.net_sales.USD, "USD")}</span></>} href="/adminmeadi/payments" detail="Paid less completed refunds" />
        <StatCard title="Outstanding payments" value={<><span>{money(data.sales.outstanding.UGX, "UGX")}</span><span>{money(data.sales.outstanding.USD, "USD")}</span></>} href="/adminmeadi/payments" />
        <StatCard title="Pending orders" value={count(data.orders.by_status.pending)} href="/adminmeadi/orders" />
        <StatCard title="Pending deliveries" value={count(data.deliveries.by_status.pending + data.deliveries.by_status.preparing + data.deliveries.by_status.ready_for_pickup)} href="/adminmeadi/deliveries" />
        <StatCard title="Low stock" value={count(data.books.low_stock)} href="/adminmeadi/inventory" detail={`${count(data.books.out_of_stock)} out of stock`} />
      </div>
      <Trend days={data.daily_trend} />
      <div className="overview-columns">
        <StatusCounts title="Order status" values={data.orders.by_status} statuses={orderStatuses} href="/adminmeadi/orders" />
        <StatusCounts title="Payment status" values={data.payments.by_status} statuses={paymentStatuses} href="/adminmeadi/payments" />
      </div>
      <StatusCounts title="Delivery status" values={data.deliveries.by_status} statuses={deliveryStatuses} href="/adminmeadi/deliveries" />
      <div className="overview-columns">
        <section className="overview-panel"><div className="overview-panel-heading"><h3>Recent orders</h3><Link to="/adminmeadi/orders">All orders</Link></div>
          {data.recent_orders.length ? <div className="admin-books-scroll"><table className="admin-books-table overview-table"><thead><tr><th>Order</th><th>Customer</th><th>Date</th><th>Total</th><th>Status</th><th>Payment</th></tr></thead><tbody>
            {data.recent_orders.map((order) => <tr key={order.id}><td><Link to={`/adminmeadi/orders/${order.id}`}>{order.order_number}</Link></td><td>{order.customer_name}</td><td>{when(order.created_at)}</td><td>{money(order.total_amount, order.currency)}</td><td><StatusBadge status={order.status} /></td><td><StatusBadge status={order.payment_status} /></td></tr>)}
          </tbody></table></div> : <EmptyState>No orders yet.</EmptyState>}
        </section>
        <section className="overview-panel"><div className="overview-panel-heading"><h3>Recent payments</h3><Link to="/adminmeadi/payments">All payments</Link></div>
          {data.recent_payments.length ? <div className="admin-books-scroll"><table className="admin-books-table overview-table"><thead><tr><th>Payment</th><th>Order</th><th>Customer</th><th>Method</th><th>Amount</th><th>Status</th><th>Date</th></tr></thead><tbody>
            {data.recent_payments.map((payment) => <tr key={payment.id}><td><Link to={`/adminmeadi/payments/${payment.id}`}>{payment.reference}</Link></td><td>{payment.order_number}</td><td>{payment.customer_name}</td><td>{payment.method_name}</td><td>{money(payment.amount, payment.currency)}</td><td><StatusBadge status={payment.status} /></td><td>{when(payment.updated_at)}</td></tr>)}
          </tbody></table></div> : <EmptyState>No payments yet.</EmptyState>}
        </section>
      </div>
      <div className="overview-columns">
        <section className="overview-panel"><div className="overview-panel-heading"><h3>Inventory alerts</h3><Link to="/adminmeadi/inventory">Inventory</Link></div>
          {data.inventory_alerts.length ? <ul className="overview-list">{data.inventory_alerts.map((book) => <li key={book.book_id}><Link to="/adminmeadi/inventory">{book.title_en}</Link><span>{count(book.stock_quantity)} in stock · threshold {count(book.low_stock_threshold)} · <StatusBadge status={book.status} /></span></li>)}</ul> : <EmptyState>No low stock alerts.</EmptyState>}
          <h4>Recent stock updates</h4>{data.recent_stock_updates.length ? <ul className="overview-list">{data.recent_stock_updates.map((item, index) => <li key={`${item.book_id}-${item.created_at}-${index}`}><Link to="/adminmeadi/inventory">{item.title_en}</Link><span>{count(item.new_quantity)} in stock · {when(item.created_at)}</span></li>)}</ul> : <EmptyState>No stock changes yet.</EmptyState>}
        </section>
        <section className="overview-panel"><div className="overview-panel-heading"><h3>Recent deliveries</h3><Link to="/adminmeadi/deliveries">All deliveries</Link></div>
          {data.recent_deliveries.length ? <div className="admin-books-scroll"><table className="admin-books-table overview-table"><thead><tr><th>Delivery</th><th>Order</th><th>Provider</th><th>Tracking</th><th>Status</th></tr></thead><tbody>
            {data.recent_deliveries.map((delivery) => <tr key={delivery.id}><td><Link to={`/adminmeadi/deliveries/${delivery.id}`}>{delivery.reference}</Link></td><td>{delivery.order_number}</td><td>{delivery.provider_name}</td><td>{delivery.tracking_number || "—"}</td><td><StatusBadge status={delivery.status} /></td></tr>)}
          </tbody></table></div> : <EmptyState>No deliveries yet.</EmptyState>}
        </section>
      </div>
      <section className="overview-panel"><div className="overview-panel-heading"><h3>Recent activity</h3><span>{data.period_start} to {data.period_end}</span></div>
        {data.recent_activity.length ? <ul className="overview-activity">{data.recent_activity.map((event, index) => <li key={`${event.kind}-${event.occurred_at}-${index}`}><span className="overview-activity-kind">{event.kind}</span><Link to={event.href}>{event.title}</Link><time dateTime={event.occurred_at}>{when(event.occurred_at)}</time></li>)}</ul> : <EmptyState>No activity in this period.</EmptyState>}
      </section>
    </>}
  </section>;
}
