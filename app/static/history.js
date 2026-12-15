// Saved terms and the Recent list. Both live in this browser's localStorage.
import { $, el } from "./dom.js";
import { lang, t } from "./i18n.js";
import { state } from "./state.js";
import { request } from "./api.js";

// ---------- saved terms ----------

// TRADE-OFF: the dictionary lives in this browser's localStorage (no accounts, ADR 0010); production
// would keep it per user on the server (upgrade when accounts exist).
const TERMS_KEY = "hotwordsDictionary";
const TERMS_MAX = 40;
export let terms = loadTerms();

function loadTerms() {
  try {
    const list = JSON.parse(localStorage.getItem(TERMS_KEY));
    return Array.isArray(list) ? list.filter((term) => typeof term === "string") : [];
  } catch {
    // Storage blocked or the value is corrupt: start with an empty dictionary.
    return [];
  }
}

// Splits on commas and newlines, trims, drops case-insensitive repeats, and stops at TERMS_MAX terms
// or when the ", "-joined text would exceed the field's maxlength (the server's limit).
export function parseTerms(text) {
  const limit = $("hotwords").maxLength;
  const seen = new Set();
  const kept = [];
  let length = 0;
  for (const raw of text.split(/[,\n]/)) {
    const term = raw.trim();
    if (!term || seen.has(term.toLowerCase())) continue;
    length += term.length + (kept.length ? 2 : 0);
    if (kept.length >= TERMS_MAX || (limit > 0 && length > limit)) break;
    seen.add(term.toLowerCase());
    kept.push(term);
  }
  return kept;
}

export function storeTerms(list) {
  terms = list;
  try {
    localStorage.setItem(TERMS_KEY, JSON.stringify(terms));
  } catch {
    // Storage blocked or full: the terms still work until the page closes.
  }
  renderTerms();
}

export function renderTerms() {
  $("terms").replaceChildren(
    ...terms.map((term) => {
      const add = el("button", { type: "button", className: "term-text", textContent: term });
      add.addEventListener("click", () => {
        $("hotwords").value = parseTerms(`${$("hotwords").value}, ${term}`).join(", ");
      });
      add.setAttribute("aria-label", t("terms.add", { term }));
      const remove = el("button", { type: "button", className: "term-remove" }); // the × is CSS
      remove.addEventListener("click", () => storeTerms(terms.filter((saved) => saved !== term)));
      remove.setAttribute("aria-label", t("terms.remove", { term }));
      return el("li", { className: "term" }, add, remove);
    }),
  );
}

// ---------- recent jobs ----------

// TRADE-OFF: history lives in this browser's localStorage because there are no accounts (ADR 0010:
// the job id is the key), and each entry's status costs a full GET of the job; production would
// keep history per user on the server with a status-only list endpoint (upgrade when accounts exist).
const HISTORY_MAX = 20;
const HISTORY_CONCURRENCY = 3;
export const HISTORY_TICK_MS = 30000;
export const historyStatus = new Map(); // job id -> API status, or "unavailable"

function loadHistory() {
  try {
    const list = JSON.parse(localStorage.getItem("jobs"));
    return Array.isArray(list) ? list.filter((entry) => entry && typeof entry.id === "string") : [];
  } catch {
    // Missing, corrupt or blocked storage: start with an empty list.
    return [];
  }
}

function saveHistory(list) {
  try {
    localStorage.setItem("jobs", JSON.stringify(list));
  } catch {
    // Not persisted when storage is blocked or full; the list still works for this visit.
  }
}

export function rememberJob(body, file) {
  const entry = { id: body.id, name: file.name, size: file.size, created_at: new Date().toISOString() };
  saveHistory([entry, ...loadHistory().filter((old) => old.id !== body.id)].slice(0, HISTORY_MAX));
}

export function forgetJob(id) {
  saveHistory(loadHistory().filter((entry) => entry.id !== id));
  historyStatus.delete(id);
  renderHistory();
}

function relativeTime(iso) {
  const seconds = Math.round((Date.parse(iso) - Date.now()) / 1000);
  const rtf = new Intl.RelativeTimeFormat(lang, { numeric: "auto" });
  for (const [unit, size] of [["day", 86400], ["hour", 3600], ["minute", 60]]) {
    if (Math.abs(seconds) >= size) return rtf.format(Math.trunc(seconds / size), unit);
  }
  return rtf.format(0, "second");
}

function historyItem(entry) {
  const status = historyStatus.get(entry.id);
  const pill = el("span", { className: "pill", textContent: status ? t(`hstatus.${status}`) : "" });
  if (status) pill.dataset.status = status;
  const button = el(
    "button",
    { type: "button", className: "history-item" },
    el("span", { className: "history-name", textContent: entry.name }),
    el("span", { className: "history-time muted small", textContent: relativeTime(entry.created_at) }),
    pill,
  );
  button.dataset.id = entry.id;
  if (state.job && state.job.id === entry.id) button.setAttribute("aria-current", "true");
  return el("li", {}, button);
}

export function renderHistory() {
  const list = loadHistory();
  const focused = document.activeElement && document.activeElement.closest("#history .history-item");
  $("history-empty").hidden = list.length > 0;
  $("history").replaceChildren(...list.map(historyItem));
  if (focused) {
    const again = [...$("history").querySelectorAll(".history-item")].find(
      (button) => button.dataset.id === focused.dataset.id,
    );
    if (again) again.focus();
  }
}

// Status of every remembered job, a few at a time; a job the server forgot is dropped silently.
export async function refreshHistory() {
  const queue = [...loadHistory()];
  const worker = async () => {
    for (let entry = queue.shift(); entry; entry = queue.shift()) {
      const res = await request(`/transcriptions/${entry.id}`);
      if (res.status === 404) forgetJob(entry.id);
      else historyStatus.set(entry.id, res.ok ? res.body.status : "unavailable");
      renderHistory();
    }
  };
  await Promise.all(Array.from({ length: HISTORY_CONCURRENCY }, worker));
}
