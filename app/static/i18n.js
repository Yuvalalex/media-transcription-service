// UI language: lookup (t, tn), the chosen language and the static text. Re-rendering of dynamic
// text after a switch is wired in main.js, because only it may import every module.
import { STRINGS } from "./strings.js";
import { $ } from "./dom.js";

const LANGS = ["en", "he"];
export let lang = "en";

export function t(key, vars = {}) {
  const text = STRINGS[lang][key] ?? STRINGS.en[key] ?? key;
  return text.replace(/\{(\w+)\}/g, (match, name) => (name in vars ? vars[name] : match));
}

// Plural form by the language's own rules; `key_other` is the fallback.
export function tn(key, n, vars = {}) {
  const form = `${key}_${new Intl.PluralRules(lang).select(n)}`;
  return t(form in STRINGS[lang] ? form : `${key}_other`, { n, ...vars });
}

// True when `key` is a known string, so a server value (a flag, a routing reason) can fall back to itself.
export const hasString = (key) => key in STRINGS.en;

export function storedLang() {
  try {
    const value = localStorage.getItem("ui-lang");
    if (LANGS.includes(value)) return value;
  } catch {
    // Storage can be blocked (privacy mode): fall through to the browser language.
  }
  return (navigator.language || "").toLowerCase().startsWith("he") ? "he" : "en";
}

function applyStatic() {
  for (const node of document.querySelectorAll("[data-i18n]")) node.textContent = t(node.dataset.i18n);
  for (const node of document.querySelectorAll("[data-i18n-aria]")) {
    node.setAttribute("aria-label", t(node.dataset.i18nAria));
  }
  for (const node of document.querySelectorAll("[data-i18n-title]")) node.title = t(node.dataset.i18nTitle);
  for (const node of document.querySelectorAll("[data-i18n-placeholder]")) {
    node.placeholder = t(node.dataset.i18nPlaceholder);
  }
}

// Switches the language and rewrites the static text; the caller re-renders what JS built.
export function setLanguage(next) {
  lang = next;
  const root = document.documentElement;
  root.lang = lang;
  root.dir = lang === "he" ? "rtl" : "ltr";
  document.title = t("title");
  applyStatic();
  const other = lang === "he" ? "en" : "he";
  const toggle = $("lang-toggle");
  toggle.lang = other;
  toggle.setAttribute("aria-label", other === "he" ? "עברית" : "English");
  $("lang-label-long").textContent = other === "he" ? "עברית" : "English";
  $("lang-label-short").textContent = other === "he" ? "עב" : "EN";
}
