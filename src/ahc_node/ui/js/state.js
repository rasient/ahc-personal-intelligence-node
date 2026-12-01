// In-memory application state. The access token lives ONLY here (and, if the user opts in, in sessionStorage
// for the current tab). It is never written to localStorage, IndexedDB, Cache Storage or a cookie.
export const state = { me: null, lang: "hu" };
const TOKEN_KEY = "ahc.tab.token";
export function loadTabToken() { try { return sessionStorage.getItem(TOKEN_KEY); } catch { return null; } }
export function saveTabToken(t) { try { t ? sessionStorage.setItem(TOKEN_KEY, t) : sessionStorage.removeItem(TOKEN_KEY); } catch { /* storage unavailable: fine */ } }
export function pref(key, def) { try { return localStorage.getItem("ahc.pref." + key) ?? def; } catch { return def; } } // non-sensitive prefs only (lang, theme)
export function setPref(key, v) { try { localStorage.setItem("ahc.pref." + key, v); } catch { /* ignore */ } }
