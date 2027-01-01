import { coverImageUrl } from "../services/apiBase.js";

export default function BookCover({ book, className }) {
  const src = coverImageUrl(book.cover_image_url);
  return src ? <img className={className} src={src} alt={`Cover of ${book.title_en}`} loading="lazy" /> : null;
}
