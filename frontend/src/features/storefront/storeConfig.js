function safeEmail(value) {
  return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(value || "") ? value : null;
}

function safePhone(value) {
  return /^[+0-9() .-]{7,32}$/.test(value || "") ? value : null;
}

function whatsappUrl(value) {
  const phone = safePhone(value?.trim());
  const digits = phone?.replace(/\D/g, "");
  return digits && digits.length >= 7 && digits.length <= 15 ? `https://wa.me/${digits}` : null;
}

function safeSocial(value) {
  try {
    const url = new URL(value);
    return url.protocol === "https:" && !url.username && !url.password ? url.href : null;
  } catch { return null; }
}

export function createStoreConfig(env = import.meta.env || {}) {
  return {
  announcement: {
    en: env.VITE_STORE_ANNOUNCEMENT_EN?.trim() || null,
    ti: env.VITE_STORE_ANNOUNCEMENT_TI?.trim() || null,
  },
  contact: {
    email: safeEmail(env.VITE_STORE_CONTACT_EMAIL?.trim()),
    phone: safePhone(env.VITE_STORE_CONTACT_PHONE?.trim()),
    whatsapp: whatsappUrl(env.VITE_STORE_WHATSAPP_NUMBER),
  },
  social: [
    ["instagram", safeSocial(env.VITE_STORE_INSTAGRAM_URL)],
    ["facebook", safeSocial(env.VITE_STORE_FACEBOOK_URL)],
    ["telegram", safeSocial(env.VITE_STORE_TELEGRAM_URL)],
  ].filter(([, url]) => url),
  };
}

export const storeConfig = createStoreConfig();
