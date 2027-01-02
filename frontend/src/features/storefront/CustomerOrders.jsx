import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { cancelCustomerOrder, getCustomerOrder, listCustomerOrders } from "../../services/customerAccountService.js";
import { coverImageUrl } from "../../services/apiBase.js";
import BilingualText, { BilingualCopy } from "./BilingualText.jsx";
import { price } from "./BookCard.jsx";
import { text } from "./translations.js";
import "../cart/Cart.css";

function Status({ value }) {
  const key = `status_${String(value || "pending").toLowerCase()}`;
  return <BilingualCopy section="checkout" id={key} />;
}

export default function CustomerOrders() {
  const { orderNumber } = useParams();
  const [orders, setOrders] = useState(null);
  const [order, setOrder] = useState(null);
  const [error, setError] = useState(false);
  const [cancelError, setCancelError] = useState("");
  const [cancelling, setCancelling] = useState(false);
  const [loading, setLoading] = useState(true);
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    let active = true;
    setLoading(true); setError(false);
    const load = orderNumber ? getCustomerOrder(orderNumber) : listCustomerOrders();
    load.then((data) => { if (active) orderNumber ? setOrder(data) : setOrders(data); })
      .catch(() => { if (active) setError(true); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [orderNumber, revision]);

  async function cancelOrder() {
    if (!order || cancelling || !globalThis.confirm(text("checkout", "confirmCancel"))) return;
    setCancelling(true); setCancelError("");
    try { setOrder(await cancelCustomerOrder(order.order_number)); }
    catch (failure) { setCancelError(failure.message || text("checkout", "cancelFailed")); }
    finally { setCancelling(false); }
  }

  return <section className="store-container customer-orders-page">
    <Link to="/account" className="store-back-link">← <BilingualCopy section="customer" id="account" /></Link>
    <BilingualCopy as="h1" variant="heading" section="checkout" id={orderNumber ? "orderNumber" : "orderHistory"} />
    {loading && <BilingualCopy as="p" role="status" section="checkout" id="loading" />}
    {error && <div className="checkout-error" role="alert"><BilingualCopy section="checkout" id={orderNumber ? "orderNotFound" : "loadError"} />
      <button type="button" onClick={() => setRevision((value) => value + 1)}><BilingualCopy section="checkout" id="retry" /></button></div>}
    {!loading && !error && !orderNumber && orders?.length === 0 && <div className="cart-empty"><BilingualCopy as="p" section="checkout" id="emptyOrders" />
      <Link to="/books"><BilingualCopy section="cart" id="continueShopping" /></Link></div>}
    {!loading && !error && !orderNumber && orders?.length > 0 && <div className="customer-order-list">{orders.map((item) => <Link key={item.order_number} className="customer-order-card" to={`/account/orders/${encodeURIComponent(item.order_number)}`}>
      <strong>{item.order_number}</strong><span><BilingualCopy section="checkout" id="orderDate" />: {new Date(item.created_at).toLocaleDateString()}</span>
      <span><BilingualCopy section="checkout" id="orderItems" params={{ count: item.item_count }} /></span>
      <span><BilingualCopy section="checkout" id="status" />: <Status value={item.status} /></span>
      <span><BilingualCopy section="checkout" id="paymentStatus" />: <Status value={item.payment_status} /></span>
      <strong>{price(item.total_amount, item.currency)}</strong>
    </Link>)}</div>}
    {!loading && !error && orderNumber && order && <>
      <div className="customer-order-meta">
        <p><BilingualCopy section="checkout" id="orderDate" />: {new Date(order.created_at).toLocaleString()}</p>
        <p><BilingualCopy section="checkout" id="status" />: <Status value={order.status} /></p>
        <p><BilingualCopy section="checkout" id="fulfillmentStatus" />: <Status value={order.fulfillment_status} /></p>
        <p><BilingualCopy section="checkout" id="paymentStatus" />: <Status value={order.payment_status} /></p>
        <p><BilingualCopy section="checkout" id="total" />: <strong>{price(order.total_amount, order.currency)}</strong></p>
      </div>
      <div className="customer-order-detail-grid">
        <section className="checkout-card"><BilingualCopy as="h2" variant="title" section="checkout" id="summary" />
          {order.items.map((item) => <article key={item.id} className="checkout-summary-line customer-order-line">
            {item.book_cover_image_url && <img src={coverImageUrl(item.book_cover_image_url) || ""} alt="" />}
            <span><BilingualText ti={item.book_title_ti} en={item.book_title} /><small><BilingualCopy section="checkout" id="orderItems" params={{ count: item.quantity }} /></small></span>
            <strong>{price(item.line_subtotal, order.currency)}</strong>
          </article>)}
        </section>
        <section className="checkout-card"><BilingualCopy as="h2" variant="title" section="checkout" id="shipping" />
          <address>{order.shipping_address.recipient_name}<br />{order.shipping_address.street_address}<br />{[order.shipping_address.city, order.shipping_address.region, order.shipping_address.country].filter(Boolean).join(", ")}<br />{order.shipping_address.phone}</address>
          {order.delivery && <div className="customer-order-subsection"><BilingualCopy as="h3" section="checkout" id="deliveryInfo" />
            <p><BilingualCopy section="checkout" id="deliveryReference" />: {order.delivery.reference}</p>
            <p>{order.delivery.provider_name} · <Status value={order.delivery.status} /></p>
            {order.delivery.tracking_number && <p><BilingualCopy section="checkout" id="trackingNumber" />: {order.delivery.tracking_number}</p>}
            {order.delivery.tracking_url && <p><a href={order.delivery.tracking_url} target="_blank" rel="noreferrer"><BilingualCopy section="checkout" id="externalTracking" /></a></p>}
            {order.delivery.estimated_delivery_date && <p><BilingualCopy section="checkout" id="estimated" />: {order.delivery.estimated_delivery_date}</p>}
            {order.delivery.shipped_at && <p><BilingualCopy section="checkout" id="shippedAt" />: {new Date(order.delivery.shipped_at).toLocaleString()}</p>}
            {order.delivery.delivered_at && <p><BilingualCopy section="checkout" id="deliveredAt" />: {new Date(order.delivery.delivered_at).toLocaleString()}</p>}
            <strong>{price(order.delivery.shipping_fee, order.delivery.currency)}</strong>
            {order.delivery.timeline?.length > 0 && <ol className="customer-delivery-timeline">{order.delivery.timeline.map((event, index) =>
              <li key={`${event.created_at}-${index}`}><Status value={event.status} /><time dateTime={event.created_at}>{new Date(event.created_at).toLocaleString()}</time></li>)}</ol>}
          </div>}
          <BilingualCopy as="h2" variant="title" section="checkout" id="billing" />
          <address>{order.billing_address.recipient_name}<br />{order.billing_address.street_address}<br />{[order.billing_address.city, order.billing_address.region, order.billing_address.country].filter(Boolean).join(", ")}<br />{order.billing_address.phone}</address>
        </section>
        <section className="checkout-card"><BilingualCopy as="h2" variant="title" section="checkout" id="paymentInfo" />
          {order.payments.length ? order.payments.map((payment) => <div key={payment.reference} className="customer-order-subsection">
            <strong>{payment.method_name}</strong><p><Status value={payment.status} /></p>
            <p>{price(payment.amount, payment.currency)}</p>{payment.instructions && <p>{payment.instructions}</p>}
          </div>) : <Status value={order.payment_status} />}
        </section>
        <section className="checkout-card"><div className="checkout-money-row"><BilingualCopy section="cart" id="subtotal" /><strong>{price(order.subtotal, order.currency)}</strong></div>
          <div className="checkout-money-row"><BilingualCopy section="checkout" id="shippingFee" /><strong>{price(order.shipping_fee, order.currency)}</strong></div>
          <div className="checkout-money-row"><BilingualCopy section="checkout" id="discount" /><strong>{price(order.discount_amount, order.currency)}</strong></div>
          <div className="checkout-money-row checkout-total"><BilingualCopy section="checkout" id="total" /><strong>{price(order.total_amount, order.currency)}</strong></div>
        </section>
      </div>
      {order.status === "pending" && <div className="customer-order-cancel"><button type="button" className="cart-remove" disabled={cancelling} onClick={cancelOrder}>
        <BilingualCopy section="checkout" id={cancelling ? "cancelling" : "cancelOrder"} />
      </button>{cancelError && <p role="alert">{cancelError}</p>}</div>}
    </>}
  </section>;
}
