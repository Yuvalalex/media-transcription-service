// The transcript on screen: segment list (live and final), result details, downloads, copy.
// Model text and filenames reach the DOM through textContent only.
import { $, el, formatTime } from "./dom.js";
import { hasString, t, tn } from "./i18n.js";
import { state } from "./state.js";
import { showError } from "./api.js";
import { rebuildSlices, sliceFor, updateTimeline } from "./timeline.js";
import { runFind } from "./find.js";
import { clearCurrent, syncPlayback } from "./playback.js";

const NEAR_BOTTOM_PX = 120;

// Swaps the whole list: the timeline, the find matches and the current row follow.
export function setRows(newRows, items) {
  state.rows = newRows;
  clearCurrent();
  $("segments").replaceChildren(...items);
  rebuildSlices();
  runFind();
}

export function appendLive(incoming) {
  const rows = state.rows;
  // Ids are 0-based and contiguous; a cancel response carries the full list, so drop what we have.
  const segments = incoming.filter((segment) => segment.id >= rows.length);
  if (!segments.length) return;
  const list = $("segments");
  const last = rows.length ? rows[rows.length - 1].item : null;
  // Follow the newest segment only when the reader is already at the bottom.
  const atBottom = !last || last.getBoundingClientRect().bottom <= innerHeight + NEAR_BOTTOM_PX;
  const built = segments.map((segment) => segmentItem(segment, true));
  const first = rows.length;
  rows.push(...built.map((b) => b.row));
  list.append(...built.map((b) => b.item));
  $("playhead").before(...built.map((b, i) => sliceFor(b.row, first + i)));
  updateTimeline();
  runFind();
  if (atBottom) built[built.length - 1].item.scrollIntoView({ block: "nearest" });
}

export function applyDirection() {
  const { config, job } = state;
  const list = $("segments");
  const code = (job.transcript && job.transcript.language) || job.requested_language;
  if (!code || !config) {
    list.dir = "auto";
    list.removeAttribute("lang");
    return;
  }
  list.dir = config.rtl_languages.includes(code) ? "rtl" : "ltr";
  list.lang = code;
}

function wordNode(word) {
  const config = state.config;
  const node = el("span", { className: "word", textContent: word.word });
  node.dataset.start = word.start;
  node.dataset.end = word.end;
  if (config && word.probability < config.low_confidence_word_probability) {
    node.classList.add("low");
    node.dataset.probability = word.probability;
    node.title = t("seg.confidence", { percent: Math.round(word.probability * 100) });
  }
  return node;
}

function flagBadge(flag) {
  const key = `flag.${flag}`;
  const known = hasString(key);
  const badge = el("span", {
    className: "badge",
    textContent: known ? t(key) : flag.replace("_", " "),
    title: known ? t(`${key}.hint`) : flag,
  });
  badge.dataset.flag = flag;
  return badge;
}

function segmentItem(segment, fresh) {
  // A segment without word timings is one clickable span covering the whole segment.
  const words = segment.words.length
    ? segment.words
    : [{ word: segment.text.trim(), start: segment.start, end: segment.end, probability: 1 }];
  const nodes = words.map(wordNode);
  const item = el(
    "li",
    { className: fresh ? "segment fresh" : "segment" },
    el("button", {
      type: "button",
      className: "time",
      textContent: formatTime(segment.start),
      title: t("seg.play"),
    }),
    el("div", { className: "text", dir: "auto" }, ...nodes),
  );
  item.dataset.start = segment.start;
  for (const flag of segment.flags) item.append(flagBadge(flag));
  const row = {
    item,
    start: segment.start,
    end: segment.end,
    unsure: segment.flags.length > 0 || nodes.some((node) => node.classList.contains("low")),
    words: words.map((w, i) => ({ node: nodes[i], start: w.start, end: w.end })),
  };
  return { row, item };
}

// Titles and badge texts were built in the old UI language; rewrite them in place.
export function relabelSegments() {
  for (const node of $("segments").querySelectorAll(".time")) node.title = t("seg.play");
  for (const node of $("segments").querySelectorAll(".word.low")) {
    node.title = t("seg.confidence", { percent: Math.round(Number(node.dataset.probability) * 100) });
  }
  for (const badge of $("segments").querySelectorAll(".badge")) badge.replaceWith(flagBadge(badge.dataset.flag));
}

// ---------- result ----------

export function renderResult() {
  const { job, player } = state;
  // One swap, so the list never shows empty between the live segments and the final ones.
  const built = job.transcript.segments.map((segment) => segmentItem(segment, false));
  setRows(built.map((b) => b.row), built.map((b) => b.item));
  renderMeta();

  $("downloads").replaceChildren(
    ...Object.entries(job.links.download).map(([format, href]) =>
      el("a", { href, textContent: format.toUpperCase(), className: "button", download: "" }),
    ),
  );
  $("result-actions").hidden = false;
  if (player && player.currentTime > 0) syncPlayback(); // The list was swapped under the playhead.
}

export function renderMeta() {
  const { config, job } = state;
  const tr = job.transcript;
  const language = config.languages[tr.language] || tr.language;
  const routed = `routed.${tr.routed_by}`;
  const stats = [
    [t("meta.language"), `${language} (${hasString(routed) ? t(routed) : tr.routed_by})`],
    [t("meta.model"), tr.model],
    [t("meta.length"), formatTime(tr.duration)],
  ];
  if (job.rtf != null) stats.push([t("meta.rtf"), String(job.rtf)]);
  const unsure = $("segments").querySelectorAll(".word.low").length;
  if (unsure) stats.push([t("meta.check"), tn("meta.checkValue", unsure)]);
  const nodes = stats.map(([label, value]) => stat(label, value));
  if (job.cached_from) nodes.push(stat(t("meta.source"), t("meta.cache"), "tag"));
  $("meta").replaceChildren(...nodes);
}

function stat(label, value, className = "") {
  return el("div", { className: "stat" }, el("dt", { textContent: label }), el("dd", { textContent: value, className }));
}

let copiedTimer = null;

export async function copyText() {
  const text = state.job.transcript.segments.map((segment) => segment.text.trim()).join("\n");
  try {
    await navigator.clipboard.writeText(text);
  } catch {
    showError(t("err.copy"));
    return;
  }
  $("copy-status").textContent = t("copied");
  clearTimeout(copiedTimer);
  copiedTimer = setTimeout(() => ($("copy-status").textContent = ""), 2000);
}
