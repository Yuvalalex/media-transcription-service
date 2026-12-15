// The upload form: service config, file choice and checks, the upload itself, microphone recording.
import { $, el, ltr, extensionOf, formatSize, formatTime } from "./dom.js";
import { t } from "./i18n.js";
import { state } from "./state.js";
import { API, api, clearError, showError, showEnvelope } from "./api.js";
import { startJob } from "./job.js";

// ---------- config and file choice ----------

export async function loadConfig() {
  state.config = await api("/config");
  const config = state.config;
  if (!config) return;
  const select = $("language");
  const names = Object.entries(config.languages).sort((a, b) => a[1].localeCompare(b[1]));
  for (const [code, name] of names) select.append(el("option", { value: code, textContent: name }));
  select.value = config.default_language || "";
  $("file").accept = config.extensions.map((e) => `.${e}`).join(",");
  renderLimits();
}

export function renderLimits() {
  const config = state.config;
  if (!config) return;
  $("limits").textContent = t("limits", {
    mb: config.limits.max_upload_mb,
    min: Math.round(config.limits.max_duration_sec / 60),
    formats: ltr(config.extensions.join(", ")),
  });
}

export function chosenFile() {
  return $("file").files[0] || null;
}

export function setFile(file) {
  const input = $("file");
  if (file) {
    const transfer = new DataTransfer();
    transfer.items.add(file);
    input.files = transfer.files;
  }
  const chosen = chosenFile();
  $("file-chip").hidden = !chosen;
  $("drop-prompt").hidden = !!chosen;
  $("file-name").textContent = chosen ? chosen.name : "";
  $("file-size").textContent = chosen ? formatSize(chosen.size) : "";
}

export function removeFile() {
  $("file").value = "";
  setFile(null);
  $("file").focus();
}

export function fileProblem(file) {
  const config = state.config;
  if (!config) return t("err.noConfig");
  if (!config.extensions.includes(extensionOf(file.name))) {
    return t("err.type", { list: ltr(config.extensions.join(", ")) });
  }
  if (file.size > config.limits.max_upload_mb * 1024 * 1024) {
    return t("err.size", { mb: config.limits.max_upload_mb });
  }
  if (file.size === 0) return t("err.empty");
  return null;
}

// ---------- upload ----------

export function upload(file) {
  const form = new FormData();
  form.append("file", file);
  form.append("language", $("language").value);
  const hotwords = $("hotwords").value.trim();
  if (hotwords) form.append("hotwords", hotwords);

  const xhr = new XMLHttpRequest();
  xhr.open("POST", `${API}/transcriptions`);
  xhr.responseType = "text";
  xhr.upload.onprogress = (event) => {
    if (!event.lengthComputable) return;
    const percent = (event.loaded / event.total) * 100;
    $("upload-progress").value = percent;
    $("upload-percent").textContent = `${Math.round(percent)}%`;
  };
  xhr.onerror = () => {
    endUpload();
    showError(t("err.uploadNetwork"));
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
      showEnvelope(body, t("err.upload", { status: xhr.status }));
      return;
    }
    startJob(body, file);
  };
  $("submit").disabled = true;
  $("upload-progress").value = 0;
  $("upload-percent").textContent = "0%";
  $("upload-status").hidden = false;
  xhr.send(form);
}

function endUpload() {
  $("submit").disabled = false;
  $("upload-status").hidden = true;
}

// ---------- record from the microphone ----------

// TRADE-OFF: the recording is held in memory until Stop and capped at 30 minutes; production would
// stream chunks to the server (upgrade when long dictation is a real use).
const RECORD_MAX_SEC = 30 * 60;
const RECORD_TICK_MS = 250;
const RECORD_TYPES = ["audio/webm;codecs=opus", "audio/webm", "audio/ogg;codecs=opus", "audio/ogg"];
let recorder = null; // the MediaRecorder while recording, else null
let recordTimer = null;

export function renderRecord() {
  $("record-label").textContent = t(recorder ? "record.stop" : "record");
}

// The type has no codec suffix so `startJob` can tell audio from video; the name carries the extension.
function recordingFile(chunks, mime) {
  const type = mime.split(";")[0] || "audio/webm";
  const ext = type.includes("ogg") ? "ogg" : type.includes("mp4") ? "m4a" : "webm";
  const stamp = new Date().toISOString().replace(/\D/g, "").slice(0, 14);
  return new File(chunks, `recording-${stamp}.${ext}`, { type });
}

function endRecording() {
  clearInterval(recordTimer);
  recorder = null;
  $("record-time").hidden = true;
  renderRecord();
}

async function startRecording() {
  clearError();
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
    return showError(t("record.unavailable"));
  }
  $("record").disabled = true; // the permission prompt can stay open: no second click meanwhile
  let mic;
  try {
    mic = await navigator.mediaDevices.getUserMedia({ audio: true });
  } catch (error) {
    const denied = error.name === "NotAllowedError" || error.name === "SecurityError";
    return showError(t(denied ? "record.denied" : "record.failed"));
  } finally {
    $("record").disabled = false;
  }
  const type = RECORD_TYPES.find((mime) => MediaRecorder.isTypeSupported(mime));
  const chunks = [];
  const active = new MediaRecorder(mic, type ? { mimeType: type } : undefined);
  active.ondataavailable = (event) => {
    if (event.data.size) chunks.push(event.data);
  };
  active.onstop = () => {
    for (const track of mic.getTracks()) track.stop();
    endRecording();
    if (chunks.length) setFile(recordingFile(chunks, active.mimeType));
    else showError(t("record.failed"));
  };
  active.start();
  recorder = active;
  renderRecord();
  const startedAt = Date.now();
  $("record-time").textContent = "00:00";
  $("record-time").hidden = false;
  recordTimer = setInterval(() => {
    const seconds = (Date.now() - startedAt) / 1000;
    $("record-time").textContent = formatTime(seconds).slice(3); // mm:ss: the cap is under an hour
    if (seconds >= RECORD_MAX_SEC) active.stop();
  }, RECORD_TICK_MS);
}

export function toggleRecording() {
  if (recorder) recorder.stop();
  else startRecording();
}
