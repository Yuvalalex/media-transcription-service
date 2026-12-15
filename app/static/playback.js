// Playback sync: highlights the current segment and word, seeks, and sets the playback speed.
import { $, reducedMotion } from "./dom.js";
import { state } from "./state.js";
import { movePlayhead, startedRowAt } from "./timeline.js";

let currentRow = -1;
let currentWord = null;
let frame = null;

// A fresh segment list has no current row or word.
export function clearCurrent() {
  currentRow = -1;
  currentWord = null;
}

function rowIndexAt(t) {
  const found = startedRowAt(t);
  return found >= 0 && t < state.rows[found].end ? found : -1;
}

function setCurrentRow(index) {
  const rows = state.rows;
  if (index === currentRow) return;
  if (currentRow >= 0 && rows[currentRow]) {
    rows[currentRow].item.classList.remove("current");
    rows[currentRow].item.removeAttribute("aria-current");
  }
  currentRow = index;
  if (index < 0) return;
  const item = rows[index].item;
  item.classList.add("current");
  item.setAttribute("aria-current", "true");
  if ($("follow").checked) {
    item.scrollIntoView({ block: "nearest", behavior: reducedMotion() ? "auto" : "smooth" });
  }
}

function setCurrentWord(node) {
  if (node === currentWord) return;
  if (currentWord) currentWord.classList.remove("current");
  currentWord = node;
  if (node) node.classList.add("current");
}

export function syncPlayback() {
  const player = state.player;
  if (!player) return;
  const t = player.currentTime;
  movePlayhead(t);
  const index = rowIndexAt(t);
  setCurrentRow(index);
  let node = null;
  if (index >= 0) {
    for (const word of state.rows[index].words) {
      if (word.start <= t && t < word.end) node = word.node;
    }
  }
  setCurrentWord(node);
}

function tick() {
  syncPlayback();
  frame = state.player && !state.player.paused ? requestAnimationFrame(tick) : null;
}

export function startTicking() {
  if (frame === null) frame = requestAnimationFrame(tick);
}

export function seekTo(seconds) {
  const player = state.player;
  if (!player) return;
  player.currentTime = seconds;
  player.play().catch(() => {
    // Autoplay can be refused before a user gesture; the seek itself still happened.
  });
  syncPlayback();
}

// ---------- playback speed ----------

const RATE_KEY = "playbackRate";

export function storedRate() {
  try {
    const value = localStorage.getItem(RATE_KEY);
    if ([...$("speed").options].some((option) => option.value === value)) return value;
  } catch {
    // Storage can be blocked: normal speed.
  }
  return "1";
}

// Both players, so whichever one the next job uses already runs at the chosen speed.
export function applyRate() {
  const rate = Number($("speed").value);
  for (const id of ["audio", "video"]) $(id).defaultPlaybackRate = $(id).playbackRate = rate;
}

export function setRate() {
  try {
    localStorage.setItem(RATE_KEY, $("speed").value);
  } catch {
    // Storage blocked: the speed holds until the page closes.
  }
  applyRate();
}
