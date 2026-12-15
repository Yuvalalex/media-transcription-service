// The confidence timeline: one slice per segment, flagged when it needs checking, plus the playhead.
import { $, el } from "./dom.js";
import { t, tn } from "./i18n.js";
import { state } from "./state.js";

// TRADE-OFF: one DOM node per segment, gaps between segments are not drawn; production would draw
// a canvas with time-proportional buckets (upgrade when 2-hour files make the strip slow).
let timelineTotal = 0;

export function sliceFor(row, index) {
  row.weight = Math.max(row.end - row.start, 0.05);
  row.offset = timelineTotal;
  timelineTotal += row.weight;
  const slice = el("span", { className: row.unsure ? "slice unsure" : "slice" });
  slice.style.flexGrow = row.weight;
  slice.dataset.index = index;
  slice.setAttribute("aria-hidden", "true");
  return slice;
}

// Drops every slice and draws one per row of state.rows.
export function rebuildSlices() {
  for (const old of $("timeline").querySelectorAll(".slice")) old.remove();
  timelineTotal = 0;
  $("playhead").before(...state.rows.map((row, index) => sliceFor(row, index)));
  updateTimeline();
}

export function updateTimeline() {
  const rows = state.rows;
  const timeline = $("timeline");
  timeline.hidden = rows.length === 0;
  $("find-bar").hidden = rows.length === 0;
  const unsure = rows.filter((row) => row.unsure).length;
  const need = unsure === 0 ? t("timeline.none") : tn("timeline.need", unsure);
  timeline.setAttribute("aria-label", `${tn("segments", rows.length)}, ${need}`);
}

// Last row whose start <= t, if t is still before its end. Lists can hold thousands of segments.
export function startedRowAt(t) {
  const rows = state.rows;
  let low = 0;
  let high = rows.length - 1;
  let found = -1;
  while (low <= high) {
    const mid = (low + high) >> 1;
    if (rows[mid].start <= t) {
      found = mid;
      low = mid + 1;
    } else {
      high = mid - 1;
    }
  }
  return found;
}

export function movePlayhead(t) {
  const rows = state.rows;
  if (!rows.length) return;
  const row = rows[startedRowAt(t)] || rows[0];
  const duration = row.end - row.start;
  const inside = duration > 0 ? Math.min(Math.max((t - row.start) / duration, 0), 1) : 0;
  $("playhead").style.insetInlineStart = `${((row.offset + inside * row.weight) / timelineTotal) * 100}%`;
}
