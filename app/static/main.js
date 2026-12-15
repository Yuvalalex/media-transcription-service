// Plain-JS UI (ADR 0008): the entry point. It wires the DOM events to the modules and re-renders
// everything built in JS when the language changes. Every string from the API or the user reaches
// the DOM through textContent, never as markup. See docs/guides/ui.md.
import { $ } from "./dom.js";
import { lang, setLanguage, storedLang, t } from "./i18n.js";
import { state } from "./state.js";
import { clearError, showError } from "./api.js";
import {
  THEMES, applyTheme, checkModelStatus, renderChip, renderModelNotice, storedTheme,
} from "./header.js";
import {
  chosenFile, fileProblem, loadConfig, removeFile, renderLimits, renderRecord, setFile,
  toggleRecording, upload,
} from "./upload.js";
import {
  HISTORY_TICK_MS, parseTerms, refreshHistory, renderHistory, renderTerms, storeTerms, terms,
} from "./history.js";
import { cancelJob, deleteJob, openJob, statusText } from "./job.js";
import { relabelSegments, renderMeta, copyText } from "./transcript.js";
import { renderFindCount, runFind, stepMatch } from "./find.js";
import { updateTimeline } from "./timeline.js";
import { applyRate, seekTo, setRate, startTicking, storedRate, syncPlayback } from "./playback.js";
import { wireShortcuts } from "./shortcuts.js";

function applyLang(next) {
  setLanguage(next);
  applyTheme(document.documentElement.dataset.theme || "system");
  renderChip();
  renderModelNotice();
  renderLimits();
  renderRecord();
  renderTerms();
  renderHistory();
  renderFindCount();
  updateTimeline();
  relabelSegments();
  $("copy-status").textContent = "";
  const job = state.job;
  if (job) {
    $("job-status").textContent = statusText();
    if (job.status === "completed" && job.transcript) renderMeta();
  }
}

function setLang(next) {
  try {
    localStorage.setItem("ui-lang", next);
  } catch {
    // Not persisted when storage is blocked; the choice still applies to this page.
  }
  applyLang(next);
}

function wire() {
  applyTheme(storedTheme()); // First: applyLang re-applies the current theme to relabel it.
  applyLang(storedLang());
  $("lang-toggle").addEventListener("click", () => setLang(lang === "he" ? "en" : "he"));
  $("theme-toggle").addEventListener("click", () => {
    const current = document.documentElement.dataset.theme || "system";
    applyTheme(THEMES[(THEMES.indexOf(current) + 1) % THEMES.length]);
  });
  $("error-dismiss").addEventListener("click", clearError);

  wireShortcuts();
  $("find").addEventListener("input", runFind);
  $("find").addEventListener("keydown", (event) => {
    if (event.key !== "Enter") return;
    event.preventDefault();
    stepMatch(event.shiftKey ? -1 : 1);
  });
  $("history").addEventListener("click", (event) => {
    const button = event.target.closest(".history-item");
    if (button) openJob(button.dataset.id);
  });
  setInterval(renderHistory, HISTORY_TICK_MS); // "2 min ago" ages while the page stays open

  $("speed").value = storedRate();
  $("speed").addEventListener("change", setRate);
  applyRate();

  $("record-row").hidden = typeof MediaRecorder === "undefined";
  $("record").addEventListener("click", toggleRecording);
  $("terms-save").addEventListener("click", () => {
    storeTerms(parseTerms([...terms, $("hotwords").value].join(",")));
  });
  if (!$("hotwords").value) $("hotwords").value = terms.join(", ");
  renderTerms();

  $("file").addEventListener("change", () => setFile(null));
  $("file-remove").addEventListener("click", removeFile);
  // A file can be dropped anywhere on the page; the overlay tells the user so.
  const hasFiles = (event) => event.dataTransfer && event.dataTransfer.types.includes("Files");
  for (const type of ["dragenter", "dragover"]) {
    document.addEventListener(type, (event) => {
      if (!hasFiles(event)) return;
      event.preventDefault();
      $("page-drop").hidden = false;
    });
  }
  document.addEventListener("dragleave", (event) => {
    if (!event.relatedTarget) $("page-drop").hidden = true;
  });
  document.addEventListener("drop", (event) => {
    if (!hasFiles(event)) return;
    event.preventDefault();
    $("page-drop").hidden = true;
    if (event.dataTransfer.files[0]) setFile(event.dataTransfer.files[0]);
  });

  $("upload-form").addEventListener("submit", (event) => {
    event.preventDefault();
    clearError();
    const file = chosenFile();
    if (!file) return showError(t("err.chooseFile"));
    const problem = fileProblem(file);
    if (problem) return showError(problem);
    upload(file);
  });
  $("cancel").addEventListener("click", cancelJob);
  $("delete").addEventListener("click", deleteJob);
  $("copy").addEventListener("click", copyText);
  $("timeline").addEventListener("click", (event) => {
    const slice = event.target.closest(".slice");
    if (slice) seekTo(state.rows[Number(slice.dataset.index)].start);
  });
  for (const id of ["audio", "video"]) {
    const media = $(id);
    const whenCurrent = (fn) => () => {
      if (media === state.player) fn();
    };
    media.addEventListener("play", whenCurrent(startTicking));
    for (const type of ["timeupdate", "seeked", "pause", "ended"]) {
      media.addEventListener(type, whenCurrent(syncPlayback));
    }
  }
  $("segments").addEventListener("click", (event) => {
    const word = event.target.closest(".word");
    const item = event.target.closest(".segment");
    if (word) seekTo(Number(word.dataset.start));
    else if (item) seekTo(Number(item.dataset.start));
  });
  $("unsure").addEventListener("change", () => {
    $("segments").classList.toggle("plain", !$("unsure").checked);
  });
}

wire();
loadConfig();
checkModelStatus();
refreshHistory();
