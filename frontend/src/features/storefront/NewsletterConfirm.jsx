import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { BilingualCopy } from "./BilingualText.jsx";
import { confirmNewsletter } from "../../services/newsletterService.js";

export default function NewsletterConfirm() {
  const [params] = useSearchParams();
  const token = params.get("token") || "";
  const [result, setResult] = useState({ status: "loading" });
  useEffect(() => {
    let active = true;
    if (!token) { setResult({ status: "invalid" }); return () => { active = false; }; }
    confirmNewsletter(token).then((value) => { if (active) setResult(value); })
      .catch(() => { if (active) setResult({ status: "error" }); });
    return () => { active = false; };
  }, [token]);
  const key = result.status === "loading" ? "confirmLoading" : result.status === "subscribed" || result.status === "already_confirmed"
    ? "confirmSuccess" : result.status === "expired" ? "confirmExpired" : result.status === "error" ? "requestError" : "confirmInvalid";
  return <section className="store-container store-info-page"><div className="store-info-card">
    <BilingualCopy as="h1" section="newsletter" id="confirmTitle" variant="heading" />
    <BilingualCopy as="p" role={result.status === "error" || result.status === "invalid" || result.status === "expired" ? "alert" : "status"} section="newsletter" id={key} />
    <Link className="store-text-link" to="/"><BilingualCopy section="information" id="returnHome" /></Link>
  </div></section>;
}
