import { useState } from "react";
import { BilingualCopy } from "./BilingualText.jsx";
import { text } from "./translations.js";
import { subscribeNewsletter } from "../../services/newsletterService.js";

export default function NewsletterSection({ compact = false }) {
  const [email, setEmail] = useState("");
  const [consent, setConsent] = useState(false);
  const [state, setState] = useState("idle");
  const [error, setError] = useState("");
  const id = compact ? "footer-news" : "home-news";

  async function submit(event) {
    event.preventDefault();
    if (state === "pending") return;
    setState("pending");
    setError("");
    try {
      await subscribeNewsletter({ email, consent });
      setState("success");
      setEmail("");
      setConsent(false);
    } catch {
      setState("error");
      setError("error");
    }
  }

  return <section className={`store-newsletter${compact ? " store-newsletter-compact" : ""}`} aria-label={text("newsletter", "title")}>
    <div><BilingualCopy as="h2" variant="heading" section="newsletter" id="title" />
      <BilingualCopy as="p" section="newsletter" id="body" /></div>
    <form className="store-newsletter-controls" onSubmit={submit}>
      <label htmlFor={`${id}-email`}><BilingualCopy section="newsletter" id="email" /></label>
      <div><input id={`${id}-email`} type="email" autoComplete="email" required maxLength={254} value={email}
        onChange={(event) => setEmail(event.target.value)} disabled={state === "pending"} />
        <button type="submit" disabled={state === "pending" || !consent}>
          <BilingualCopy section="newsletter" id={state === "pending" ? "submitting" : "subscribe"} />
        </button></div>
      <label className="store-newsletter-consent" htmlFor={`${id}-consent`}>
        <input id={`${id}-consent`} type="checkbox" checked={consent} onChange={(event) => setConsent(event.target.checked)} disabled={state === "pending"} />
        <BilingualCopy section="newsletter" id="consent" />
      </label>
      <BilingualCopy as="p" className="store-newsletter-note" section="newsletter" id="doubleOptIn" />
      {state === "success" && <BilingualCopy as="p" role="status" section="newsletter" id="success" />}
      {state === "error" && <BilingualCopy as="p" role="alert" section="newsletter" id={error} />}
    </form>
  </section>;
}
