import { copy } from "./translations.js";

export default function BilingualText({ ti, en, as: Tag = "span", variant = "body", align = "start", className = "", ...rest }) {
  const translated = Boolean(ti?.trim());
  return <Tag {...rest} className={`store-bilingual store-bilingual-${variant} store-bilingual-${align} ${translated ? "" : "store-bilingual-pending"} ${className}`.trim()}>
    {translated && <span className="store-bilingual-ti" lang="ti">{ti}</span>}
    <span className={translated ? "store-bilingual-en" : "store-bilingual-fallback"} lang="en">{en}</span>
  </Tag>;
}

export function BilingualCopy({ section, id, params, ...props }) {
  const value = copy(section, id, params);
  return <BilingualText ti={value.ti} en={value.en} {...props} />;
}
