import { Link } from "react-router-dom";
import { BilingualCopy } from "./BilingualText.jsx";
import BookCard from "./BookCard.jsx";
import NewsletterSection from "./NewsletterSection.jsx";
import usePublicBooks from "./usePublicBooks.js";
import { text } from "./translations.js";

const benefits = ["selection", "payment", "delivery", "support"];

export function HeroSection() {
  return <section className="store-hero"><img className="store-hero-image" src="/images/storefront-hero.png" alt="" fetchPriority="high" />
    <div className="store-hero-shade" /><div className="store-hero-content"><BilingualCopy as="p" section="home" id="eyebrow" variant="eyebrow" />
      <BilingualCopy as="h1" section="home" id="headline" variant="hero" />
      <BilingualCopy as="p" section="home" id="introduction" />
      <Link className="store-button store-button-gold" to="/books"><BilingualCopy section="home" id="browse" /><span aria-hidden="true">↗</span></Link>
    </div>
  </section>;
}

export function StoreBenefits() {
  return <section className="store-section" aria-label={text("home", "benefits")}><div className="store-container">
    <BilingualCopy as="h2" section="home" id="benefits" variant="heading" />
    <div className="store-benefit-grid">{benefits.map((kind, index) => <article className="store-benefit" key={kind}>
      <div className="store-benefit-number" aria-hidden="true">0{index + 1}</div>
      <BilingualCopy as="h3" section="benefits" id={`${kind}Title`} variant="heading" />
      <BilingualCopy as="p" section="benefits" id={`${kind}Body`} />
    </article>)}</div>
  </div></section>;
}

export function FeaturedBooks({ books, loading, error, retry }) {
  const featured = books?.filter((book) => book.is_active).slice(-4).reverse() || [];
  return <section className="store-section store-featured"><div className="store-container">
    <div className="store-section-heading"><div><BilingualCopy as="h2" section="home" id="featured" variant="heading" /><BilingualCopy as="p" section="home" id="featuredIntro" /></div>
      <Link to="/books" className="store-text-link"><BilingualCopy section="home" id="viewAll" /><span aria-hidden="true">↗</span></Link></div>
    {loading && <BilingualCopy as="p" role="status" section="catalog" id="loading" />}
    {error && <div role="alert" className="store-message"><BilingualCopy as="p" section="home" id="featuredError" /><button type="button" onClick={retry}><BilingualCopy section="catalog" id="retry" /></button></div>}
    {!loading && !error && featured.length === 0 && <BilingualCopy as="p" className="store-message" section="home" id="featuredEmpty" />}
    {!loading && !error && featured.length > 0 && <div className="store-book-grid">{featured.map((book) => <BookCard key={book.id} book={book} />)}</div>}
  </div></section>;
}

export default function Storefront({ initialBooks = null }) {
  const catalog = usePublicBooks(initialBooks);
  return <>
    <HeroSection />
    <StoreBenefits />
    <FeaturedBooks {...catalog} />
    <section className="store-promo"><div className="store-container store-promo-inner"><div className="store-promo-mark" aria-hidden="true">M</div><div>
      <BilingualCopy as="h2" section="home" id="promotion" variant="heading" /><BilingualCopy as="p" section="home" id="promotionBody" />
      <Link className="store-button store-button-light" to="/books"><BilingualCopy section="home" id="promotionAction" /><span aria-hidden="true">↗</span></Link>
    </div></div></section>
    <div className="store-container store-home-newsletter"><NewsletterSection /></div>
  </>;
}
