// Keyboard shortcuts and their help dialog.
import { $ } from "./dom.js";
import { state } from "./state.js";
import { syncPlayback } from "./playback.js";

const SEEK_STEP_SEC = 5;
let shortcutsOpener = null;

function openShortcuts() {
  const dialog = $("shortcuts");
  if (dialog.open) return;
  shortcutsOpener = document.activeElement;
  dialog.showModal();
}

function togglePlayback() {
  const player = state.player;
  if (player.paused) {
    player.play().catch(() => {
      // Autoplay can be refused before a user gesture; the next key press is one.
    });
  } else {
    player.pause();
  }
}

function seekBy(seconds) {
  const player = state.player;
  const end = Number.isFinite(player.duration) ? player.duration : Infinity;
  player.currentTime = Math.min(Math.max(player.currentTime + seconds, 0), end);
  syncPlayback();
}

function onKey(event) {
  if (event.defaultPrevented || event.ctrlKey || event.metaKey || event.altKey) return;
  if ($("shortcuts").open) return;
  const target = event.target;
  // Typing, native controls and the media element's own keys keep their meaning.
  if (target.closest("input, select, textarea, audio, video, [contenteditable]:not([contenteditable=false])")) return;
  const key = event.key.length === 1 ? event.key.toLowerCase() : event.key;
  const playable = state.player && state.player.src;
  if (key === "?") {
    event.preventDefault();
    openShortcuts();
  } else if (key === "/" && !$("find-bar").hidden) {
    event.preventDefault();
    $("find").focus();
    $("find").select();
  } else if (playable && (key === "k" || (key === " " && !target.closest("button, a, summary")))) {
    event.preventDefault();
    togglePlayback();
  } else if (playable && (key === "j" || key === "ArrowLeft")) {
    event.preventDefault();
    seekBy(-SEEK_STEP_SEC);
  } else if (playable && (key === "l" || key === "ArrowRight")) {
    event.preventDefault();
    seekBy(SEEK_STEP_SEC);
  }
}

export function wireShortcuts() {
  document.addEventListener("keydown", onKey);
  $("shortcuts-open").addEventListener("click", openShortcuts);
  $("shortcuts-close").addEventListener("click", () => $("shortcuts").close());
  $("shortcuts").addEventListener("close", () => {
    if (shortcutsOpener && shortcutsOpener.isConnected) shortcutsOpener.focus();
    shortcutsOpener = null;
  });
}
