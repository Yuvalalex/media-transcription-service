// Plain-JS UI (ADR 0008). Every string from the API or the user reaches the DOM through
// textContent, never as markup. See docs/guides/ui.md.
"use strict";

const API = "/api/v1";
const POLL_MS = 2000;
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
let segmentButtons = [];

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
  $("result").hidden = true;
  $("segments").replaceChildren();
  segmentButtons = [];

  // The user's own file plays back locally; the server has no media endpoint.
  mediaUrl = URL.createObjectURL(file);
  player = file.type.startsWith("video/") ? $("video") : $("audio");
  // Only ever a same-origin blob: URL minted by the browser, never text from the file.
  if (new URL(mediaUrl).protocol === "blob:") {
    player.src = mediaUrl;
  }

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

  const partial = job.status === "processing" && job.partial_segments;
  $("partial").hidden = !(partial && partial.length);
  if (partial && partial.length) {
    $("partial").textContent = partial.map((s) => s.text.trim()).join(" ");
  }

  $("job-status").textContent = statusText();
  if (job.status === "completed") renderResult();
  if (job.status === "failed" && job.error) showEnvelope({ error: job.error }, "The transcription failed.");
  if (!terminal) pollTimer = setTimeout(poll, POLL_MS);
}

function statusText() {
  switch (job.status) {
    case "queued":
      return job.queue_position ? `Queued (position ${job.queue_position})` : "Queued";
    case "processing":
      return `Transcribing: ${Math.round(job.progress * 100)}%`;
    case "completed":
      return "Done";
    case "failed":
      return "Failed";
    default:
      return "Cancelled";
  }
}

async function poll() {
  const fresh = await api(`/transcriptions/${job.id}`);
  if (!fresh) return; // The error is shown; a deleted or expired job ends the loop.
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
  $("meta").textContent = parts.join(" · ");

  $("downloads").replaceChildren(
    ...Object.entries(job.links.download).map(([format, href]) =>
      el("a", { href, textContent: format.toUpperCase(), className: "button", download: "" }),
    ),
  );

  if (player) player.hidden = false;
  segmentButtons = t.segments.map((segment) => segmentItem(segment));
  $("segments").replaceChildren(...segmentButtons.map((b) => el("li", {}, b)));
  $("result").hidden = false;
}

function segmentItem(segment) {
  const button = el(
    "button",
    { type: "button", className: "segment" },
    el("time", { textContent: formatTime(segment.start) }),
    el("span", { className: "text", dir: "auto", textContent: segment.text.trim() }),
  );
  for (const flag of segment.flags) {
    button.append(
      el("span", {
        className: "badge",
        textContent: flag.replace("_", " "),
        title: FLAG_HINTS[flag] || flag,
      }),
    );
  }
  button.dataset.start = segment.start;
  button.dataset.end = segment.end;
  button.addEventListener("click", () => {
    if (!player) return;
    player.currentTime = segment.start;
    player.play();
  });
  return button;
}

function highlightCurrent() {
  const now = player.currentTime;
  for (const button of segmentButtons) {
    const current = now >= Number(button.dataset.start) && now < Number(button.dataset.end);
    button.classList.toggle("current", current);
    if (current) button.setAttribute("aria-current", "true");
    else button.removeAttribute("aria-current");
  }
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
    $(id).addEventListener("timeupdate", () => {
      if ($(id) === player) highlightCurrent();
    });
  }
}

wire();
loadConfig();
