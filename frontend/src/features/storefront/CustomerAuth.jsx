import { useState } from "react";
import { Link, Navigate, useLocation, useNavigate } from "react-router-dom";
import { BilingualCopy } from "./BilingualText.jsx";
import { text } from "./translations.js";
import { isValidCustomerPassword } from "./passwordPolicy.js";
import { useCustomer } from "./CustomerContext.jsx";
import { registerCustomer, requestVerification, confirmVerification, requestPasswordReset, confirmPasswordReset } from "../../services/customerAccountService.js";

const T = ({ id, ...props }) => <BilingualCopy section="customer" id={id} {...props} />;
const emailValid = (value) => /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(value);
const phoneValid = (value) => /^[+0-9() .-]{7,32}$/.test(value) && (value.match(/\d/g) || []).length >= 7;

function Field({ id, value, onChange, type = "text", required = false, autoComplete, reveal = false }) {
  const [visible, setVisible] = useState(false);
  return <div className="store-account-field"><label htmlFor={id}><T id={id} /></label>
    <span className="store-account-input"><input id={id} name={id} type={reveal ? (visible ? "text" : "password") : type}
      autoComplete={autoComplete} required={required} value={value} onChange={(event) => onChange(event.target.value)} />
      {reveal && <button type="button" onClick={() => setVisible(!visible)}><T id={visible ? "hide" : "show"} /></button>}</span>
  </div>;
}

export default function CustomerAuth({ mode }) {
  const location = useLocation();
  const navigate = useNavigate();
  const { customer, checking, login } = useCustomer();
  const emailHint = new URLSearchParams(location.search).get("email") || "";
  const codeHint = new URLSearchParams(location.search).get("code") || "";
  const [form, setForm] = useState({ first_name: "", last_name: "", email: emailHint, phone: "", password: "", confirm_password: "", current_password: "", new_password: "", code: codeHint });
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState(location.state?.message || "");
  const [complete, setComplete] = useState(false);
  const set = (key) => (value) => setForm((old) => ({ ...old, [key]: value }));
  const isGuestPage = ["login", "register"].includes(mode);
  if (checking) return <T as="p" role="status" className="store-account-loading" id="loading" />;
  if (isGuestPage && customer) return <Navigate to="/account" replace />;

  async function submit(event) {
    event.preventDefault();
    if (pending) return;
    setError(""); setNotice("");
    if (!emailValid(form.email)) { setError(text("customer", "invalidEmail")); return; }
    if (["register", "reset"].includes(mode)) {
      if (!isValidCustomerPassword(form.password)) { setError(text("customer", "weakPassword")); return; }
      if (form.password !== form.confirm_password) { setError(text("customer", "mismatch")); return; }
    }
    if (mode === "register" && (!form.first_name.trim() || !form.last_name.trim() || !phoneValid(form.phone))) {
      setError(text("customer", !phoneValid(form.phone) ? "invalidPhone" : "required")); return;
    }
    setPending(true);
    try {
      if (mode === "login") {
        await login(form.email, form.password);
        const from = location.state?.from;
        navigate(typeof from === "string" && (from === "/checkout" || from.startsWith("/account")) ? from : "/account", { replace: true });
      } else if (mode === "register") {
        const response = await registerCustomer({ first_name: form.first_name.trim(), last_name: form.last_name.trim(), email: form.email, phone: form.phone.trim(), password: form.password });
        navigate(`/verify-email?${new URLSearchParams({ email: form.email })}`, { state: { verificationAvailable: response.verification_available } });
      } else if (mode === "verify") {
        await confirmVerification(form.email, form.code.trim());
        setNotice(text("customer", "verificationDone")); setComplete(true);
      } else if (mode === "forgot") {
        await requestPasswordReset(form.email);
        setNotice(text("customer", "resetRequested")); setComplete(true);
      } else if (mode === "reset") {
        await confirmPasswordReset({ email: form.email, code: form.code.trim(), new_password: form.password });
        setNotice(text("customer", "resetDone")); setComplete(true);
      }
    } catch (failure) { setError(mode === "login" ? text("customer", "loginFailed") : failure.message || text("customer", "requestFailed")); }
    finally { setPending(false); }
  }

  async function resend() {
    if (pending || !emailValid(form.email)) { setError(text("customer", "invalidEmail")); return; }
    setPending(true); setError(""); setNotice("");
    try { await requestVerification(form.email); setNotice(text("customer", "verificationSent")); }
    catch (failure) { setError(failure.message || text("customer", "requestFailed")); }
    finally { setPending(false); }
  }

  return <section className="store-container store-account-page"><div className="store-account-panel">
    <T as="h1" variant="heading" id={mode} />
    {mode === "login" && <T as="p" id="loginHelp" />}
    {mode === "register" && <T as="p" id="passwordPolicy" />}
    {mode === "verify" && location.state && <T as="p" id={location.state.verificationAvailable ? "registrationReceived" : "emailUnavailable"} />}
    {notice && <p role="status" className="store-account-success">{notice}</p>}
    {error && <p role="alert" className="store-account-error">{error}</p>}
    {!complete && <form onSubmit={submit} className="store-account-form">
      {mode === "register" && <><Field id="first_name" value={form.first_name} onChange={set("first_name")} required autoComplete="given-name" />
        <Field id="last_name" value={form.last_name} onChange={set("last_name")} required autoComplete="family-name" /></>}
      <Field id="email" value={form.email} onChange={set("email")} type="email" required autoComplete="email" />
      {mode === "register" && <Field id="phone" value={form.phone} onChange={set("phone")} type="tel" required autoComplete="tel" />}
      {["login", "register", "reset"].includes(mode) && <Field id={mode === "reset" ? "new_password" : "password"} value={form.password} onChange={set("password")} required reveal autoComplete={mode === "login" ? "current-password" : "new-password"} />}
      {["register", "reset"].includes(mode) && <Field id="confirm_password" value={form.confirm_password} onChange={set("confirm_password")} required reveal autoComplete="new-password" />}
      {["verify", "reset"].includes(mode) && <Field id="code" value={form.code} onChange={set("code")} required autoComplete="one-time-code" />}
      <button className="store-button store-button-gold" type="submit" disabled={pending}><T id={{ login: "submitLogin", register: "submitRegister", verify: "submitVerify", forgot: "submitForgot", reset: "submitReset" }[mode]} /></button>
    </form>}
    {mode === "verify" && <button className="store-account-link-button" type="button" disabled={pending} onClick={resend}><T id="resend" /></button>}
    <div className="store-account-links">
      {mode === "login" && <><Link to="/register"><T id="register" /></Link><Link to="/forgot-password"><T id="forgot" /></Link></>}
      {mode !== "login" && <Link to="/login"><T id="backToLogin" /></Link>}
    </div>
  </div></section>;
}
