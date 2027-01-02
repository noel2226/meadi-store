import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { getCheckoutOptions, placeCustomerOrder } from "../../services/customerAccountService.js";
import { coverImageUrl } from "../../services/apiBase.js";
import { useCustomer } from "../storefront/CustomerContext.jsx";
import BilingualText, { BilingualCopy } from "../storefront/BilingualText.jsx";
import { price } from "../storefront/BookCard.jsx";
import { text } from "../storefront/translations.js";
import { useCart } from "./CartContext.jsx";
import "./Cart.css";

const blankAddress = { recipient_name: "", phone: "", country: "", region: "", city: "", district: "", street_address: "", postal_code: "", address_type: "home" };
const addressFields = ["recipient_name", "phone", "country", "region", "city", "district", "street_address", "postal_code"];
const idempotencyKey = () => globalThis.crypto?.randomUUID?.() || `checkout-${Date.now()}-${Math.random().toString(36).slice(2)}`;

function NewAddress({ title, value, onChange }) {
  return <fieldset className="checkout-address-form"><legend><BilingualCopy section="checkout" id={title} /></legend>
    {addressFields.map((field) => <label key={field} className="checkout-field"><BilingualCopy section="customer" id={field} />
      <input value={value[field] ?? ""} required={!['district', 'postal_code'].includes(field)} maxLength={field === "street_address" ? 255 : 200}
        onChange={(event) => onChange((current) => ({ ...current, [field]: event.target.value }))} />
    </label>)}
    <label className="checkout-field"><BilingualCopy section="customer" id="address_type" />
      <select value={value.address_type} onChange={(event) => onChange((current) => ({ ...current, address_type: event.target.value }))}>
        {["home", "work", "other"].map((item) => <option key={item} value={item}>{item}</option>)}
      </select>
    </label>
  </fieldset>;
}

function AddressChoice({ id, value, onChange, addresses }) {
  return <label className="checkout-field"><BilingualCopy section="checkout" id={id} />
    <select value={value} onChange={(event) => onChange(event.target.value)}>
      {addresses.map((address) => <option key={address.id} value={String(address.id)}>
        {[address.recipient_name, address.street_address, address.city].filter(Boolean).join(" · ")}
      </option>)}
      <option value="new">{text("checkout", "newAddress")}</option>
    </select>
  </label>;
}

export default function CheckoutPage() {
  const { customer } = useCustomer();
  const cart = useCart();
  const navigate = useNavigate();
  const addresses = customer?.addresses || [];
  const [shippingChoice, setShippingChoice] = useState(() => String(addresses.find((item) => item.is_default_shipping)?.id ?? addresses[0]?.id ?? "new"));
  const [billingChoice, setBillingChoice] = useState(() => String(addresses.find((item) => item.is_default_billing)?.id ?? addresses[0]?.id ?? "new"));
  const [sameBilling, setSameBilling] = useState(true);
  const [shippingDraft, setShippingDraft] = useState(() => ({ ...blankAddress,
    recipient_name: [customer?.first_name, customer?.last_name].filter(Boolean).join(" "), phone: customer?.phone || "" }));
  const [billingDraft, setBillingDraft] = useState(blankAddress);
  const [saveNew, setSaveNew] = useState(true);
  const [options, setOptions] = useState(null);
  const [loadingOptions, setLoadingOptions] = useState(true);
  const [loadError, setLoadError] = useState(false);
  const [optionsRevision, setOptionsRevision] = useState(0);
  const [deliveryId, setDeliveryId] = useState("");
  const [paymentId, setPaymentId] = useState("");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const [key] = useState(idempotencyKey);
  const submitLock = useRef(false);

  useEffect(() => {
    let active = true;
    setLoadingOptions(true); setLoadError(false);
    getCheckoutOptions(cart.currency).then((result) => {
      if (!active) return;
      setLoadError(false);
      setOptions(result);
      setDeliveryId((current) => result.delivery_options.some((entry) => String(entry.id) === current) ? current : String(result.delivery_options[0]?.id || ""));
      setPaymentId((current) => result.payment_methods.some((entry) => String(entry.id) === current) ? current : String(result.payment_methods[0]?.id || ""));
    }).catch(() => { if (active) setLoadError(true); })
      .finally(() => { if (active) setLoadingOptions(false); });
    return () => { active = false; };
  }, [cart.currency, optionsRevision]);

  const delivery = options?.delivery_options.find((entry) => String(entry.id) === deliveryId);
  const payment = options?.payment_methods.find((entry) => String(entry.id) === paymentId);
  const needsDelivery = cart.cartItems.some((item) => item.book_format === "physical");
  const shippingFee = needsDelivery ? Number(delivery?.shipping_fee || 0) : 0;
  const total = useMemo(() => Math.round((cart.subtotal + shippingFee) * 100) / 100, [cart.subtotal, shippingFee]);
  const allAvailable = cart.cartItems.length > 0 && cart.cartItems.every((item) => item.available);

  async function submit(event) {
    event.preventDefault();
    if (submitLock.current || pending) return;
    if (!allAvailable) { setError("unavailable"); return; }
    if (needsDelivery && !delivery) { setError("delivery"); return; }
    if (total > 0 && !payment) { setError("payment"); return; }
    submitLock.current = true; setPending(true); setError("");
    const shippingIsNew = shippingChoice === "new";
    const billChoice = sameBilling ? shippingChoice : billingChoice;
    const billingIsNew = billChoice === "new";
    const addressData = (value) => ({ ...value, district: value.district?.trim() || null, postal_code: value.postal_code?.trim() || null });
    const payload = {
      shipping_address_id: shippingIsNew ? null : Number(shippingChoice),
      shipping_address: shippingIsNew ? addressData(shippingDraft) : null,
      billing_address_id: billingIsNew ? null : Number(billChoice),
      billing_address: billingIsNew ? addressData(sameBilling ? shippingDraft : billingDraft) : null,
      save_new_addresses: saveNew && (shippingIsNew || billingIsNew),
      delivery_provider_id: needsDelivery ? Number(deliveryId) : null, payment_method_id: payment ? Number(paymentId) : null,
      currency: cart.currency, idempotency_key: key,
    };
    try {
      const order = await placeCustomerOrder(payload);
      cart.orderPlaced();
      navigate(`/account/orders/${encodeURIComponent(order.order_number)}`, { replace: true, state: { placed: true } });
    } catch (failure) {
      setError(failure.message || "failed");
    } finally { submitLock.current = false; setPending(false); }
  }

  if (cart.loading || loadingOptions) return <section className="store-container checkout-page"><BilingualCopy as="h1" variant="heading" section="checkout" id="title" /><BilingualCopy as="p" role="status" section="checkout" id="loading" /></section>;
  return <section className="store-container checkout-page">
    <BilingualCopy as="h1" variant="heading" section="checkout" id="title" />
    <BilingualCopy as="p" section="checkout" id="introduction" />
    {(loadError || error) && <div role="alert" className="checkout-error"><BilingualCopy section="checkout" id={loadError ? "loadError" : error === "unavailable" ? "invalidCart" : error === "delivery" ? "deliveryUnavailable" : error === "payment" ? "paymentUnavailable" : "failed"} />
      {error && !["unavailable", "delivery", "payment", "failed"].includes(error) && <p lang="en">{error}</p>}
      {loadError && <button type="button" onClick={() => setOptionsRevision((value) => value + 1)}><BilingualCopy section="checkout" id="retry" /></button>}
    </div>}
    {!cart.cartItems.length && <div className="cart-empty"><BilingualCopy as="h2" variant="title" section="cart" id="emptyTitle" /><Link to="/books"><BilingualCopy section="cart" id="continueShopping" /></Link></div>}
    {!!cart.cartItems.length && <form className="checkout-layout" onSubmit={submit}>
      <div className="checkout-fields">
        <section className="checkout-card"><BilingualCopy as="h2" variant="title" section="checkout" id="shipping" />
          <AddressChoice id="shipping" value={shippingChoice} onChange={setShippingChoice} addresses={addresses} />
          {shippingChoice === "new" && <NewAddress title="shipping" value={shippingDraft} onChange={setShippingDraft} />}
          <label className="checkout-check"><input type="checkbox" checked={sameBilling} onChange={(event) => setSameBilling(event.target.checked)} />
            <BilingualCopy section="checkout" id="sameBilling" /></label>
        </section>
        {!sameBilling && <section className="checkout-card"><BilingualCopy as="h2" variant="title" section="checkout" id="billing" />
          <AddressChoice id="billing" value={billingChoice} onChange={setBillingChoice} addresses={addresses} />
          {billingChoice === "new" && <NewAddress title="billing" value={billingDraft} onChange={setBillingDraft} />}
        </section>}
        {(shippingChoice === "new" || (!sameBilling && billingChoice === "new")) && <label className="checkout-check"><input type="checkbox" checked={saveNew} onChange={(event) => setSaveNew(event.target.checked)} />
          <BilingualCopy section="checkout" id="saveAddress" /></label>}
        <section className="checkout-card"><BilingualCopy as="h2" variant="title" section="checkout" id="delivery" />
          {!needsDelivery ? <BilingualCopy as="p" section="checkout" id="noDeliveryNeeded" /> : options?.delivery_options.length ? <div className="checkout-options">{options.delivery_options.map((item) => <label key={item.id} className={`checkout-option${String(item.id) === deliveryId ? " is-selected" : ""}`}>
            <input type="radio" name="delivery" value={item.id} checked={String(item.id) === deliveryId} onChange={() => setDeliveryId(String(item.id))} />
            <span><strong>{item.name}</strong><small><BilingualCopy section="checkout" id="providerType" />: {item.provider_type}</small>{item.description && <small>{item.description}</small>}
              {item.service_area && <small>{item.service_area}</small>}{item.estimated_days && <small><BilingualCopy section="checkout" id="estimated" />: {item.estimated_days}</small>}
              <b>{price(item.shipping_fee, item.currency)}</b>{item.instructions && <small>{item.instructions}</small>}</span>
          </label>)}</div> : <BilingualCopy as="p" section="checkout" id="deliveryUnavailable" />}
          {needsDelivery && <BilingualCopy as="p" section="checkout" id="deliveryManaged" />}
        </section>
        <section className="checkout-card"><BilingualCopy as="h2" variant="title" section="checkout" id="payment" />
          {options?.payment_methods.length ? <div className="checkout-options">{options.payment_methods.map((item) => <label key={item.id} className={`checkout-option${String(item.id) === paymentId ? " is-selected" : ""}`}>
            <input type="radio" name="payment" value={item.id} checked={String(item.id) === paymentId} onChange={() => setPaymentId(String(item.id))} />
            <span><strong>{item.name}</strong><small><BilingualCopy section="checkout" id="paymentType" />: {item.method_type}</small>{item.description && <small>{item.description}</small>}
              <small>{item.method_type === "cash_on_delivery" ? <BilingualCopy section="checkout" id="codNote" /> : <BilingualCopy section="checkout" id="pendingPayment" />}</small>
              {item.public_metadata.instructions && <small>{item.public_metadata.instructions}</small>}
              {item.public_metadata.merchant_label && <small>{item.public_metadata.merchant_label}</small>}
              {item.public_metadata.account_name && <small>{item.public_metadata.account_name}</small>}
              {item.public_metadata.account_number && <small>{item.public_metadata.account_number}</small>}
            </span>
          </label>)}</div> : <BilingualCopy as="p" section="checkout" id="paymentUnavailable" />}
          <BilingualCopy as="p" section="checkout" id="paymentUnavailableNote" />
        </section>
      </div>
      <aside className="checkout-summary"><BilingualCopy as="h2" variant="title" section="checkout" id="summary" />
        <div className="checkout-summary-items">{cart.cartItems.map((item) => <div key={item.id} className="checkout-summary-line">
          {item.cover_image_url && <img src={coverImageUrl(item.cover_image_url)} alt="" />}
          <span><BilingualText ti={item.title_ti} en={item.title_en} /> <small>× {item.quantity}</small></span>
          <strong>{price(item.line_subtotal, cart.currency)}</strong>
        </div>)}</div>
        <div className="checkout-money-row"><BilingualCopy section="cart" id="subtotal" /><strong>{price(cart.subtotal, cart.currency)}</strong></div>
        <div className="checkout-money-row"><BilingualCopy section="checkout" id="shippingFee" /><strong>{price(shippingFee, cart.currency)}</strong></div>
        <div className="checkout-money-row"><BilingualCopy section="checkout" id="discount" /><strong>{price(0, cart.currency)}</strong></div>
        <div className="checkout-money-row checkout-total"><BilingualCopy section="checkout" id="total" /><strong>{price(total, cart.currency)}</strong></div>
        <button type="submit" className="store-button store-button-gold" disabled={pending || loadError || (needsDelivery && !delivery) || (total > 0 && !payment) || !allAvailable}>
          <BilingualCopy section="checkout" id={pending ? "placingOrder" : "placeOrder"} />
        </button>
      </aside>
    </form>}
  </section>;
}
