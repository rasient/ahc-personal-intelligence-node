import { en } from "./i18n/en.js";
import { hu } from "./i18n/hu.js";
import { pref, setPref } from "./state.js";

export const LANGS = { hu, en };
let lang = "hu";
const listeners = new Set();

export function detectLang() {
  const saved = pref("lang", null);
  if (saved && LANGS[saved]) return saved;
  const nav = (navigator.language || "hu").slice(0, 2).toLowerCase();
  return LANGS[nav] ? nav : "en";
}
export function getLang() { return lang; }
export function setLang(l, persist = true) {
  if (!LANGS[l]) return;
  lang = l; document.documentElement.lang = l;
  if (persist) setPref("lang", l);
  listeners.forEach((f) => f(l));
}
export function onLang(f) { listeners.add(f); return () => listeners.delete(f); }
export function t(key, params) {
  let s = LANGS[lang]?.[key] ?? en[key] ?? key;
  if (params) for (const [k, v] of Object.entries(params)) s = s.split("{" + k + "}").join(String(v));
  return s;
}
