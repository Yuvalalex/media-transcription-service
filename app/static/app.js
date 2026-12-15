// Plain-JS UI (ADR 0008). Every string from the API or the user reaches the DOM through
// textContent, never as markup. See docs/guides/ui.md.
"use strict";

const API = "/api/v1";
const POLL_QUEUED_MS = 2000;
const POLL_PROCESSING_MS = 1000;
const NEAR_BOTTOM_PX = 120;
const TERMINAL = new Set(["completed", "failed", "cancelled"]);
const FLAG_HINTS = {
  possible_hallucination: "The model may have invented this text (silence, noise or repetition).",
  low_confidence: "The model was unsure about this segment. Check it against the audio.",
};

const $ = (id) => document.getElementById(id);

let config = null;
let job = null;
let pollTimer = null;
let mediaUrl = null;
let player = null;
// One entry per rendered segment, sorted by start: {item, start, end, words: [{node, start, end}]}.
let rows = [];
let currentRow = -1;
let currentWord = null;
let frame = null;

const reducedMotion = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

function showError(message, requestId) {
  $("error-message").textContent = message;
  $("error-request-id").textContent = requestId ? `Request ID: ${requestId}` : "";
  $("error").hidden = false;
}

function clearError() {
  $("error").hidden = true;
}

function showEnvelope(body, fallback) {
  const err = body && body.error;
  showError(err && err.message ? err.message : fallback, err && err.request_id);
}

async function api(path, options) {
  let response;
  try {
    response = await fetch(API + path, options);
  } catch {
    showError("Could not reach the service. Check your connection and try again.");
    return null;
  }
  const text = await response.text();
  let body = null;
  try {
    body = text ? JSON.parse(text) : null;
  } catch {
    // Not JSON (e.g. a proxy error page): fall through to the status-based message.
  }
  if (!response.ok) {
    showEnvelope(body, `Request failed (HTTP ${response.status}).`);
    return null;
  }
  return body || {};
}

function extensionOf(name) {
  const dot = name.lastIndexOf(".");
  return dot < 0 ? "" : name.slice(dot + 1).toLowerCase();
}

function formatTime(seconds) {
  const s = Math.max(0, Math.floor(seconds));
  const pad = (n) => String(n).padStart(2, "0");
  return `${pad(Math.floor(s / 3600))}:${pad(Math.floor((s % 3600) / 60))}:${pad(s % 60)}`;
}

function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  Object.assign(node, props);
  node.append(...children);
  return node;
}

// ---------- config and file choice ----------

async function loadConfig() {
  config = await api("/config");
  if (!config) return;
  const select = $("language");
  const names = Object.entries(config.languages).sort((a, b) => a[1].localeCompare(b[1]));
  for (const [code, name] of names) select.append(el("option", { value: code, textContent: name }));
  select.value = config.default_language || "";
  $("file").accept = config.extensions.map((e) => `.${e}`).join(",");
  $("limits").textContent =
    `Up to ${config.limits.max_upload_mb} MB and ${Math.round(config.limits.max_duration_sec / 60)} min. ` +
    `Formats: ${config.extensions.join(", ")}.`;
}

function chosenFile() {
  return $("file").files[0] || null;
}

function setFile(file) {
  const input = $("file");
  if (file) {
    const transfer = new DataTransfer();
    transfer.items.add(file);
    input.files = transfer.files;
  }
  $("drop-text").textContent = chosenFile() ? chosenFile().name : "Drop a file here or click to choose one";
}

function fileProblem(file) {
  if (!config) return "The service configuration has not loaded yet. Reload the page.";
  if (!config.extensions.includes(extensionOf(file.name))) {
    return `Unsupported file type. Use one of: ${config.extensions.join(", ")}.`;
  }
  if (file.size > config.limits.max_upload_mb * 1024 * 1024) {
    return `The file is larger than the ${config.limits.max_upload_mb} MB limit.`;
  }
  if (file.size === 0) return "The file is empty.";
  return null;
}

// ---------- upload ----------

function upload(file) {
  const form = new FormData();
  form.append("file", file);
  form.append("language", $("language").value);
  const hotwords = $("hotwords").value.trim();
  if (hotwords) form.append("hotwords", hotwords);

  const xhr = new XMLHttpRequest();
  xhr.open("POST", `${API}/transcriptions`);
  xhr.responseType = "text";
  xhr.upload.onprogress = (event) => {
    if (event.lengthComputable) $("upload-progress").value = (event.loaded / event.total) * 100;
  };
  xhr.onerror = () => {
    endUpload();
    showError("The upload failed. Check your connection and try again.");
  };
  xhr.onload = () => {
    endUpload();
    let body = null;
    try {
      body = JSON.parse(xhr.responseText);
    } catch {
      // Not JSON: use the status-based message below.
    }
    if (xhr.status !== 202 || !body || !body.id) {
      showEnvelope(body, `The upload failed (HTTP ${xhr.status}).`);
      return;
    }
    startJob(body, file);
  };
  $("submit").disabled = true;
  $("upload-progress").value = 0;
  $("upload-progress").hidden = false;
  xhr.send(form);
}

function endUpload() {
  $("submit").disabled = false;
  $("upload-progress").hidden = true;
}

// ---------- job lifecycle ----------

function releaseMedia() {
  if (mediaUrl) URL.revokeObjectURL(mediaUrl);
  mediaUrl = null;
  player = null;
  for (const id of ["audio", "video"]) {
    $(id).removeAttribute("src");
    $(id).hidden = true;
  }
}

function startJob(body, file) {
  clearTimeout(pollTimer);
  releaseMedia();
  setRows([], []);
  $("meta").textContent = "";
  $("downloads").hidden = true;

  // The user's own file plays back locally; the server has no media endpoint.
  // A browser-minted blob: URL over the file's bytes (slice copies nothing), never its name or text.
  mediaUrl = URL.createObjectURL(file.slice(0, file.size, file.type));
  player = file.type.startsWith("video/") ? $("video") : $("audio");
  player.src = mediaUrl;
  player.hidden = false;

  $("job-file").textContent = file.name;
  $("job").hidden = false;
  render(body);
}

function render(next) {
  job = next;
  const terminal = TERMINAL.has(job.status);
  $("cancel").hidden = terminal;
  $("job-progress").hidden = job.status !== "processing";
  $("job-progress").value = job.progress * 100;
  applyDirection();

  if (job.status === "processing" && job.partial_segments) appendLive(job.partial_segments);
  $("job-status").textContent = statusText();
  if (job.status === "completed") renderResult();
  if (job.status === "failed" && job.error) showEnvelope({ error: job.error }, "The transcription failed.");
  if (!terminal) {
    pollTimer = setTimeout(poll, job.status === "queued" ? POLL_QUEUED_MS : POLL_PROCESSING_MS);
  }
}

function statusText() {
  switch (job.status) {
    case "queued":
      return job.queue_position ? `Queued (position ${job.queue_position})` : "Queued";
    case "processing": {
      const percent = Math.round(job.progress * 100);
      const count = rows.length;
      return `Transcribing: ${percent}%` + (count ? ` · ${count} segment${count === 1 ? "" : "s"}` : "");
    }
    case "completed":
      return "Done";
    case "failed":
      return "Failed";
    default:
      return "Cancelled";
  }
}

async function poll() {
  const id = job.id;
  // Only the segments not rendered yet: a 2-hour file must not resend its whole list each second.
  const fresh = await api(`/transcriptions/${id}?segments_from=${rows.length}`);
  if (!fresh) return; // The error is shown; a deleted or expired job ends the loop.
  if (!job || job.id !== id) return; // Deleted or replaced while the request was in flight.
  render(fresh);
}

async function cancelJob() {
  clearTimeout(pollTimer);
  const fresh = await api(`/transcriptions/${job.id}/cancel`, { method: "POST" });
  render(fresh || job);
}

async function deleteJob() {
  clearTimeout(pollTimer);
  const gone = await api(`/transcriptions/${job.id}`, { method: "DELETE" });
  if (!gone) return;
  releaseMedia();
  setRows([], []);
  job = null;
  $("job").hidden = true;
  clearError();
}

// ---------- result ----------

function renderResult() {
  const t = job.transcript;
  const language = config.languages[t.language] || t.language;
  const parts = [
    `${language} (${t.routed_by})`,
    `model ${t.model}`,
    `${formatTime(t.duration)} long`,
  ];
  if (job.rtf != null) parts.push(`RTF ${job.rtf}`);
  if (job.cached_from) parts.push("served from cache");

  // One swap, so the list never shows empty between the live segments and the final ones.
  const built = t.segments.map((segment) => segmentItem(segment, false));
  setRows(built.map((b) => b.row), built.map((b) => b.item));
  const unsure = $("segments").querySelectorAll(".word.low").length;
  if (unsure) parts.push(`${unsure} unsure ${unsure === 1 ? "word" : "words"}`);
  $("meta").textContent = parts.join(" · ");

  $("downloads").replaceChildren(
    ...Object.entries(job.links.download).map(([format, href]) =>
      el("a", { href, textContent: format.toUpperCase(), className: "button", download: "" }),
    ),
  );
  $("downloads").hidden = false;
  if (player && player.currentTime > 0) syncPlayback(); // The list was swapped under the playhead.
}

// ---------- segment list ----------

function setRows(newRows, items) {
  rows = newRows;
  currentRow = -1;
  currentWord = null;
  $("segments").replaceChildren(...items);
}

function appendLive(incoming) {
  // Ids are 0-based and contiguous; a cancel response carries the full list, so drop what we have.
  const segments = incoming.filter((segment) => segment.id >= rows.length);
  if (!segments.length) return;
  const list = $("segments");
  const last = rows.length ? rows[rows.length - 1].item : null;
  // Follow the newest segment only when the reader is already at the bottom.
  const atBottom = !last || last.getBoundingClientRect().bottom <= innerHeight + NEAR_BOTTOM_PX;
  const built = segments.map((segment) => segmentItem(segment, true));
  rows.push(...built.map((b) => b.row));
  list.append(...built.map((b) => b.item));
  if (atBottom) built[built.length - 1].item.scrollIntoView({ block: "nearest" });
}

function applyDirection() {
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
  const node = el("span", { className: "word", textContent: word.word });
  node.dataset.start = word.start;
  node.dataset.end = word.end;
  if (config && word.probability < config.low_confidence_word_probability) {
    node.classList.add("low");
    node.title = `Confidence ${Math.round(word.probability * 100)}%`;
  }
  return node;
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
      title: "Play from here",
    }),
    el("div", { className: "text", dir: "auto" }, ...nodes),
  );
  item.dataset.start = segment.start;
  for (const flag of segment.flags) {
    item.append(
      el("span", {
        className: "badge",
        textContent: flag.replace("_", " "),
        title: FLAG_HINTS[flag] || flag,
      }),
    );
  }
  const row = {
    item,
    start: segment.start,
    end: segment.end,
    words: words.map((w, i) => ({ node: nodes[i], start: w.start, end: w.end })),
  };
  return { row, item };
}

function seekTo(seconds) {
  if (!player) return;
  player.currentTime = seconds;
  player.play().catch(() => {
    // Autoplay can be refused before a user gesture; the seek itself still happened.
  });
  syncPlayback();
}

// ---------- playback sync ----------

// Last row whose start <= t, if t is still before its end. Lists can hold thousands of segments.
function rowIndexAt(t) {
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
  return found >= 0 && t < rows[found].end ? found : -1;
}

function setCurrentRow(index) {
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

function syncPlayback() {
  if (!player) return;
  const t = player.currentTime;
  const index = rowIndexAt(t);
  setCurrentRow(index);
  let node = null;
  if (index >= 0) {
    for (const word of rows[index].words) {
      if (word.start <= t && t < word.end) node = word.node;
    }
  }
  setCurrentWord(node);
}

function tick() {
  syncPlayback();
  frame = player && !player.paused ? requestAnimationFrame(tick) : null;
}

function startTicking() {
  if (frame === null) frame = requestAnimationFrame(tick);
}

// ---------- wiring ----------

function wire() {
  $("file").addEventListener("change", () => setFile(null));
  const drop = $("drop");
  for (const type of ["dragenter", "dragover"]) {
    drop.addEventListener(type, (event) => {
      event.preventDefault();
      drop.classList.add("over");
    });
  }
  for (const type of ["dragleave", "drop"]) {
    drop.addEventListener(type, () => drop.classList.remove("over"));
  }
  drop.addEventListener("drop", (event) => {
    event.preventDefault();
    if (event.dataTransfer.files[0]) setFile(event.dataTransfer.files[0]);
  });

  $("upload-form").addEventListener("submit", (event) => {
    event.preventDefault();
    clearError();
    const file = chosenFile();
    if (!file) return showError("Choose a file first.");
    const problem = fileProblem(file);
    if (problem) return showError(problem);
    upload(file);
  });
  $("cancel").addEventListener("click", cancelJob);
  $("delete").addEventListener("click", deleteJob);
  for (const id of ["audio", "video"]) {
    const media = $(id);
    const whenCurrent = (fn) => () => {
      if (media === player) fn();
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

// ---------- model status (first start downloads the model) ----------

const MODEL_STATUS_POLL_MS = 3000;
const MODEL_LOADING_TEXT =
  "Loading the transcription model… The first start downloads it once (about 3 GB) and can " +
  "take several minutes. You can upload now: your file waits in the queue.";

function showModelStatus(text, downloadedMb) {
  $("model-status-text").textContent = text;
  $("model-status-progress").textContent =
    downloadedMb > 0 ? `Downloaded so far: ${downloadedMb} MB` : "";
  $("model-status").hidden = false;
}

// /ready is outside /api/v1 and answers 503 while loading, which is expected here, not an error.
async function checkModelStatus() {
  let again = true;
  try {
    const response = await fetch("/ready");
    const body = await response.json().catch(() => ({}));
    if (response.ok) {
      $("model-status").hidden = true;
      again = false;
    } else if (body.reason === "model_failed") {
      $("model-status").hidden = true;
      showError("The transcription model failed to load. Check the server logs (make logs).");
      again = false;
    } else if (body.reason === "low_disk") {
      showModelStatus("The server is low on disk space; new uploads may be refused.", 0);
    } else if (body.reason === "model_loading") {
      showModelStatus(MODEL_LOADING_TEXT, body.downloaded_mb);
    }
  } catch {
    // The server is restarting or unreachable: keep polling quietly.
  }
  if (again) setTimeout(checkModelStatus, MODEL_STATUS_POLL_MS);
}

wire();
loadConfig();
checkModelStatus();
