import { Link } from "react-router-dom";
import { BilingualCopy } from "./BilingualText.jsx";
import NewsletterSection from "./NewsletterSection.jsx";
import { storeConfig } from "./storeConfig.js";

function FooterLink({ to, section = "navigation", id }) {
  return <Link to={to}><BilingualCopy section={section} id={id} /></Link>;
}

export default function StoreFooter() {
  const { contact, social } = storeConfig;
  return <footer className="store-footer"><div className="store-footer-inner">
    <NewsletterSection compact />
    <div className="store-footer-grid">
      <div><div className="store-footer-brand">Meadi Store</div><BilingualCopy as="p" section="information" id="aboutBody" /></div>
      <div><BilingualCopy as="h3" variant="heading" section="footer" id="explore" /><FooterLink to="/" id="home" /><FooterLink to="/books" id="books" /><FooterLink to="/categories" id="categories" /></div>
      <div><BilingualCopy as="h3" variant="heading" section="footer" id="support" /><FooterLink to="/contact" id="contact" /><FooterLink to="/faq" id="faq" /><FooterLink to="/account" id="account" /></div>
      <div><BilingualCopy as="h3" variant="heading" section="footer" id="information" /><FooterLink to="/about" id="about" /><FooterLink to="/privacy" section="footer" id="privacy" /><FooterLink to="/terms" section="footer" id="terms" /></div>
      <div><BilingualCopy as="h3" variant="heading" section="navigation" id="contact" />
        {contact.email && <a href={`mailto:${contact.email}`}>{contact.email}</a>}
        {contact.phone && <a href={`tel:${contact.phone.replace(/[^+0-9]/g, "")}`}>{contact.phone}</a>}
        {!contact.email && !contact.phone && <BilingualCopy as="p" section="footer" id="noContact" />}
        {social.length > 0 && <><BilingualCopy as="h3" variant="heading" section="footer" id="social" />{social.map(([name, url]) => <a key={name} href={url} target="_blank" rel="noreferrer">{name}</a>)}</>}
      </div>
    </div>
    <div className="store-footer-bottom"><span>© {new Date().getFullYear()} <BilingualCopy section="footer" id="copyright" /></span><div><FooterLink to="/privacy" section="footer" id="privacy" /><FooterLink to="/terms" section="footer" id="terms" /></div></div>
  </div></footer>;
}
