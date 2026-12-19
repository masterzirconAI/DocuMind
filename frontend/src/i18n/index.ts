/**
 * Lightweight i18n. The French source text is the key: `t("Documents")`. English comes from `en.ts`;
 * a string missing there falls back to French, so screens can be translated progressively.
 * The language is fixed for the page's lifetime (changing it reloads), which keeps module-level labels simple.
 */
import { en } from "./en";

export type Lang = "fr" | "en";
const STORAGE_KEY = "documind-lang";

function detect(): Lang {
  try {
    const saved = localStorage.getItem(STORAGE_KEY);
    if (saved === "fr" || saved === "en") return saved;
  } catch { /* storage unavailable */ }
  return typeof navigator !== "undefined" && /^en\b/i.test(navigator.language) ? "en" : "fr";
}

export const lang: Lang = detect();
export const locale = lang === "en" ? "en-GB" : "fr-FR";
if (typeof document !== "undefined") document.documentElement.lang = lang;

export function t(fr: string, vars?: Record<string, string | number>): string {
  let out = lang === "en" ? en[fr] ?? fr : fr;
  if (vars) for (const [k, v] of Object.entries(vars)) out = out.split(`{${k}}`).join(String(v));
  return out;
}

export function setLang(next: Lang) {
  if (next === lang) return;
  try { localStorage.setItem(STORAGE_KEY, next); } catch { /* ignore */ }
  window.location.reload();
}
