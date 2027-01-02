import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { BilingualCopy } from "./BilingualText.jsx";
import { unsubscribeNewsletter } from "../../services/newsletterService.js";

export default function NewsletterUnsubscribe() {
  const [params] = useSearchParams();
  const token = params.get("token") || "";
  const [state, setState] = useState("ready");
  async function confirm() {
    if (!token || state === "pending") return;
    setState("pending");
    try {
      const result = await unsubscribeNewsletter(token);
      setState(result.status === "unsubscribed" ? "done" : "invalid");
    } catch { setState("error"); }
  }
  const key = state === "done" ? "unsubscribeSuccess" : state === "invalid" || !token ? "confirmInvalid"
    : state === "error" ? "requestError" : state === "pending" ? "submitting" : "unsubscribeBody";
  return <section className="store-container store-info-page"><div className="store-info-card">
    <BilingualCopy as="h1" section="newsletter" id="unsubscribeTitle" variant="heading" />
    <BilingualCopy as="p" role={state === "error" || state === "invalid" || !token ? "alert" : "status"} section="newsletter" id={key} />
    {state === "ready" && token && <button type="button" className="store-button" onClick={confirm}><BilingualCopy section="newsletter" id="unsubscribeAction" /></button>}
    <Link className="store-text-link" to="/"><BilingualCopy section="information" id="returnHome" /></Link>
  </div></section>;
}
