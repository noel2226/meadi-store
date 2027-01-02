import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { BilingualCopy } from "./BilingualText.jsx";
import { text } from "./translations.js";
import { isValidCustomerPassword } from "./passwordPolicy.js";
import { useCustomer } from "./CustomerContext.jsx";
import { updateCustomerProfile, changeCustomerPassword, addCustomerAddress, updateCustomerAddress, deleteCustomerAddress, getCustomerProfile } from "../../services/customerAccountService.js";

const T = ({ id, ...props }) => <BilingualCopy section="customer" id={id} {...props} />;
const fields = ["recipient_name", "phone", "country", "region", "district", "city", "street_address", "postal_code"];
const required = new Set(["recipient_name", "phone", "country", "region", "city", "street_address"]);
const emptyAddress = { recipient_name: "", phone: "", country: "", region: "", district: "", city: "", street_address: "", postal_code: "", address_type: "home", is_default_shipping: false, is_default_billing: false };

function Input({ id, value, onChange, type = "text", required: needed = false }) {
  return <label className="store-account-field"><T id={id} /><input name={id} type={type} value={value ?? ""} onChange={(event) => onChange(event.target.value)} required={needed} /></label>;
}

function AddressForm({ address, pending, onSave, onCancel }) {
  const [value, setValue] = useState(address ? { ...emptyAddress, ...address } : emptyAddress);
  return <form className="store-account-form" onSubmit={(event) => { event.preventDefault(); onSave(value); }}>
    {fields.map((id) => <Input key={id} id={id} value={value[id]} required={required.has(id)} onChange={(entry) => setValue((old) => ({ ...old, [id]: entry }))} />)}
    <label className="store-account-field"><T id="address_type" /><select value={value.address_type} onChange={(event) => setValue((old) => ({ ...old, address_type: event.target.value }))}>
      {["home", "work", "other"].map((id) => <option key={id} value={id}>{text("customer", id)}</option>)}
    </select></label>
    {["is_default_shipping", "is_default_billing"].map((key) => <label key={key} className="store-account-check"><input type="checkbox" checked={value[key]} onChange={(event) => setValue((old) => ({ ...old, [key]: event.target.checked }))} />
      <T id={key === "is_default_shipping" ? "shipping" : "billing"} /></label>)}
    <div className="store-account-actions"><button type="submit" disabled={pending} className="store-button store-button-gold"><T id="saveAddress" /></button>
      <button type="button" disabled={pending} onClick={onCancel}><T id="cancel" /></button></div>
  </form>;
}

export default function CustomerAccount({ mode = "account" }) {
  const { customer, refresh, clear, logout } = useCustomer();
  const navigate = useNavigate();
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [profile, setProfile] = useState({ first_name: customer.first_name || "", last_name: customer.last_name || "", phone: customer.phone || "" });
  const [passwords, setPasswords] = useState({ current_password: "", new_password: "", confirm_password: "" });
  const [editing, setEditing] = useState(null);
  async function run(action, successKey) {
    if (pending) return;
    setPending(true); setError(""); setNotice("");
    try {
      await action();
      refresh(await getCustomerProfile());
      if (successKey) setNotice(text("customer", successKey));
    } catch (failure) { setError(failure.message || text("customer", "requestFailed")); }
    finally { setPending(false); }
  }
  async function signOut() {
    if (pending) return;
    setPending(true); setError("");
    try { await logout(); navigate("/", { replace: true }); }
    catch (failure) { setError(failure.message || text("customer", "requestFailed")); }
    finally { setPending(false); }
  }
  async function savePassword(event) {
    event.preventDefault();
    if (pending) return;
    if (!isValidCustomerPassword(passwords.new_password)) { setError(text("customer", "weakPassword")); return; }
    if (passwords.new_password !== passwords.confirm_password) { setError(text("customer", "mismatch")); return; }
    setPending(true); setError("");
    try {
      await changeCustomerPassword(passwords.current_password, passwords.new_password);
      clear(); navigate("/login", { replace: true, state: { message: text("customer", "passwordChanged") } });
    } catch (failure) { setError(failure.message || text("customer", "requestFailed")); }
    finally { setPending(false); }
  }
  return <section className="store-container store-account-page"><div className="store-account-panel store-account-wide">
    <T as="h1" variant="heading" id={mode === "orders" ? "orders" : mode} />
    <nav className="store-account-tabs"><Link to="/account"><T id="account" /></Link><Link to="/account/profile"><T id="profile" /></Link><Link to="/account/addresses"><T id="addresses" /></Link><Link to="/account/orders"><T id="orders" /></Link></nav>
    {error && <p className="store-account-error" role="alert">{error}</p>}
    {notice && <p className="store-account-success" role="status">{notice}</p>}
    {mode === "account" && <div className="store-account-summary">
      <h2>{[customer.first_name, customer.last_name].filter(Boolean).join(" ") || customer.email}</h2>
      <dl><div><dt><T id="email" /></dt><dd>{customer.email}</dd></div>
        {customer.phone && <div><dt><T id="phone" /></dt><dd>{customer.phone}</dd></div>}
        <div><dt><T id="status" /></dt><dd><T id={customer.status} /></dd></div>
        {customer.created_at && <div><dt><T id="created" /></dt><dd>{new Date(customer.created_at).toLocaleDateString()}</dd></div>}</dl>
    </div>}
    {mode === "orders" && <T as="p" id="ordersPending" />}
    {mode === "profile" && <><form className="store-account-form" onSubmit={(event) => {
      event.preventDefault(); run(() => updateCustomerProfile({ first_name: profile.first_name, last_name: profile.last_name, phone: profile.phone || null }), "profileSaved");
    }}>
      <Input id="first_name" value={profile.first_name} required onChange={(value) => setProfile((old) => ({ ...old, first_name: value }))} />
      <Input id="last_name" value={profile.last_name} required onChange={(value) => setProfile((old) => ({ ...old, last_name: value }))} />
      <Input id="phone" value={profile.phone} type="tel" onChange={(value) => setProfile((old) => ({ ...old, phone: value }))} />
      <div className="store-account-readonly"><T id="email" /><span>{customer.email}</span></div>
      <button className="store-button store-button-gold" type="submit" disabled={pending}><T id="save" /></button></form>
      <form className="store-account-form store-account-password" onSubmit={savePassword}><T as="h2" id="changePassword" />
        <Input id="current_password" value={passwords.current_password} required type="password" onChange={(value) => setPasswords((old) => ({ ...old, current_password: value }))} />
        <Input id="new_password" value={passwords.new_password} required type="password" onChange={(value) => setPasswords((old) => ({ ...old, new_password: value }))} />
        <Input id="confirm_password" value={passwords.confirm_password} required type="password" onChange={(value) => setPasswords((old) => ({ ...old, confirm_password: value }))} />
        <button className="store-button store-button-gold" type="submit" disabled={pending}><T id="changePassword" /></button></form></>}
    {mode === "addresses" && <><button className="store-button store-button-gold" type="button" disabled={pending} onClick={() => setEditing("new")}><T id="addAddress" /></button>
      {editing && <AddressForm key={editing === "new" ? "new" : editing.id} address={editing === "new" ? null : editing} pending={pending}
        onCancel={() => setEditing(null)} onSave={(data) => {
          const payload = { ...data, district: data.district || null, postal_code: data.postal_code || null };
          run(async () => { if (editing === "new") await addCustomerAddress(payload);
            else await updateCustomerAddress(editing.id, payload); setEditing(null); }, "addressSaved");
        }} />}
      {customer.addresses.length === 0 && <T as="p" id="noAddresses" />}
      <div className="store-address-grid">{customer.addresses.map((address) => <article key={address.id} className="store-address-card">
        <h2>{address.recipient_name}</h2><p>{address.street_address}, {address.city}, {address.region}, {address.country}</p><p>{address.phone}</p>
        {address.is_default_shipping && <T as="p" id="shipping" />}{address.is_default_billing && <T as="p" id="billing" />}
        <div className="store-account-actions"><button type="button" disabled={pending} onClick={() => setEditing(address)}><T id="edit" /></button>
          <button type="button" disabled={pending} onClick={() => { if (window.confirm(text("customer", "deleteConfirm"))) run(() => deleteCustomerAddress(address.id), "addressDeleted"); }}><T id="delete" /></button></div>
      </article>)}</div></>}
    <button className="store-account-link-button" type="button" disabled={pending} onClick={signOut}><T id="logout" /></button>
  </div></section>;
}
