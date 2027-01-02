import { Link } from "react-router-dom";
import { BilingualCopy } from "./BilingualText.jsx";
import { storeConfig } from "./storeConfig.js";

const channelCopy = {
  whatsapp: "contactWhatsApp", instagram: "contactInstagram", facebook: "contactFacebook",
  telegram: "contactTelegram", email: "contactEmail",
};

function ContactIcon({ kind }) {
  const paths = {
    whatsapp: <><path d="M20 11.5a8.5 8.5 0 0 1-12.6 7.4L3 20l1.2-4.1A8.5 8.5 0 1 1 20 11.5Z" /><path d="M8 8c.3 2.8 2.2 4.7 5 5l1-1 2 1c-.2 1.2-.9 1.8-2.2 1.8-3.2-.2-6.2-3.2-6.4-6.4C7.4 7.1 8 6.4 9.2 6.2l1 2-1 1" /></>,
    instagram: <><rect x="3" y="3" width="18" height="18" rx="5" /><circle cx="12" cy="12" r="4" /><circle cx="17.5" cy="6.5" r=".8" /></>,
    facebook: <path d="M14 21v-8h3l.5-3H14V8c0-.9.3-1.5 1.6-1.5H18V3.8c-.4-.1-1.5-.2-2.8-.2-2.8 0-4.7 1.7-4.7 4.8V10H8v3h2.5v8Z" />,
    telegram: <><path d="m22 3-7 18-4-7-7-4Z" /><path d="m11 14 5-5" /></>,
    email: <><rect x="2" y="4" width="20" height="16" rx="2" /><path d="m3 6 9 7 9-7" /></>,
  };
  return <svg aria-hidden="true" viewBox="0 0 24 24" focusable="false">{paths[kind]}</svg>;
}

const pages = {
  about: ["aboutTitle", "aboutBody"], contact: ["contactTitle", "contactBody"],
  faq: ["faqTitle", "faqBody"], privacy: ["privacyTitle", "privacyBody"],
  terms: ["termsTitle", "termsBody"], account: ["accountTitle", "accountBody"],
  cart: ["cartTitle", "cartBody"],
};

export default function InformationPage({ page }) {
  const [title, body] = pages[page];
  const { email, phone, whatsapp } = storeConfig.contact;
  const links = [
    ...(whatsapp ? [["whatsapp", whatsapp]] : []),
    ...storeConfig.social,
    ...(email ? [["email", `mailto:${email}`]] : []),
  ];
  return <section className="store-container store-info-page"><div className="store-info-card">
    <BilingualCopy as="h1" section="information" id={title} variant="heading" />
    <BilingualCopy as="p" section="information" id={body} />
    {page === "contact" && <div className="store-contact-list">
      {links.length > 0 && <BilingualCopy as="h2" variant="title" section="information" id="contactChannels" />}
      {links.map(([kind, url]) => <a key={kind} href={url} className="store-contact-link"
        target={kind === "email" ? undefined : "_blank"} rel={kind === "email" ? undefined : "noopener noreferrer"}>
        <ContactIcon kind={kind} /><span><BilingualCopy section="information" id={channelCopy[kind]} />
          {kind === "email" && <small>{email}</small>}</span>
      </a>)}
      {phone && <a href={`tel:${phone.replace(/[^+0-9]/g, "")}`}>{phone}</a>}
      {links.length === 0 && !phone && <BilingualCopy as="p" section="information" id="contactMissing" />}
    </div>}
    <Link className="store-text-link" to="/"><BilingualCopy section="information" id="returnHome" /><span aria-hidden="true">↗</span></Link>
  </div></section>;
}
