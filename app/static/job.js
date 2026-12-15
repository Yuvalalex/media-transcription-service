// The job on screen: start, reopen, live updates (SSE with polling fallback), cancel, delete.
import { $ } from "./dom.js";
import { t, tn } from "./i18n.js";
import { state } from "./state.js";
import { API, api, clearError, request, showEnvelope, showFailure } from "./api.js";
import { forgetJob, historyStatus, rememberJob, renderHistory } from "./history.js";
import { appendLive, applyDirection, renderResult, setRows } from "./transcript.js";
import { renderFindCount } from "./find.js";
import { applyRate } from "./playback.js";

const POLL_QUEUED_MS = 2000;
const POLL_PROCESSING_MS = 1000;
const TERMINAL = new Set(["completed", "failed", "cancelled"]);

let pollTimer = null;
let stream = null; // EventSource of the job on screen while it is queued or processing (ADR 0019)
let streamFailedFor = null; // id of a job whose stream broke: it is polled instead
let mediaUrl = null;

function releaseMedia() {
  if (mediaUrl) URL.revokeObjectURL(mediaUrl);
  mediaUrl = null;
  state.player = null;
  for (const id of ["audio", "video"]) {
    $(id).removeAttribute("src");
    $(id).hidden = true;
  }
}

// A reopened job has no media (the server has no media endpoint): note it, hide the playhead.
function setPlayback(available) {
  $("playback-note").hidden = available;
  $("playhead").hidden = !available;
}

function resetJob() {
  clearTimeout(pollTimer);
  closeStream();
  releaseMedia();
  setRows([], []);
  $("meta").replaceChildren();
  $("result-actions").hidden = true;
  $("copy-status").textContent = "";
  $("find").value = "";
  renderFindCount();
}

function showJobPanel() {
  $("empty").hidden = true;
  $("job").hidden = false;
}

export function startJob(body, file) {
  resetJob();
  setPlayback(true);

  // The user's own file plays back locally; the server has no media endpoint.
  // A browser-minted blob: URL over the file's bytes (slice copies nothing), never its name or text.
  mediaUrl = URL.createObjectURL(file.slice(0, file.size, file.type));
  state.player = file.type.startsWith("video/") ? $("video") : $("audio");
  state.player.src = mediaUrl;
  state.player.hidden = false;
  applyRate(); // loading a source resets playbackRate; defaultPlaybackRate survives it

  $("job-file").textContent = file.name;
  showJobPanel();
  rememberJob(body, file);
  render(body);
}

export async function openJob(id) {
  if (state.job && state.job.id === id) return;
  const res = await request(`/transcriptions/${id}`);
  if (!res.ok) {
    if (res.status === 404) forgetJob(id);
    showFailure(res);
    return;
  }
  resetJob();
  setPlayback(false);
  $("job-file").textContent = res.body.filename;
  showJobPanel();
  render(res.body);
}

function render(next) {
  const job = (state.job = next);
  const terminal = TERMINAL.has(job.status);
  const percent = Math.round(job.progress * 100);
  $("cancel").hidden = terminal;
  $("job-progress-box").hidden = job.status !== "processing";
  $("job-progress").value = job.progress * 100;
  $("job-percent").textContent = `${percent}%`;
  applyDirection();

  if (job.status === "processing" && job.partial_segments) appendLive(job.partial_segments);
  $("skeleton").hidden = terminal || state.rows.length > 0;
  $("job-status").dataset.status = job.status;
  $("job-status").textContent = statusText();
  historyStatus.set(job.id, job.status);
  renderHistory();
  if (job.status === "completed") renderResult();
  if (job.status === "failed" && job.error) showEnvelope({ error: job.error }, t("err.jobFailed"));
  if (terminal) closeStream();
  else if (!stream && !openStream(job.id)) {
    pollTimer = setTimeout(poll, job.status === "queued" ? POLL_QUEUED_MS : POLL_PROCESSING_MS);
  }
}

function closeStream() {
  if (stream) stream.close();
  stream = null;
}

// Server-sent events push each job change; the segments already rendered are skipped server-side.
// Returns false when polling must take over (no EventSource, or this job's stream already broke).
function openStream(id) {
  if (typeof EventSource === "undefined" || streamFailedFor === id) return false;
  stream = new EventSource(`${API}/transcriptions/${id}/events?segments_from=${state.rows.length}`);
  stream.onmessage = (event) => {
    if (state.job && state.job.id === id) render(JSON.parse(event.data));
  };
  stream.onerror = () => {
    closeStream();
    if (!state.job || state.job.id !== id || TERMINAL.has(state.job.status)) return;
    streamFailedFor = id;
    poll();
  };
  return true;
}

export function statusText() {
  const job = state.job;
  switch (job.status) {
    case "queued":
      return job.queue_position ? t("status.queuedAt", { n: job.queue_position }) : t("status.queued");
    case "processing": {
      const percent = Math.round(job.progress * 100);
      const count = state.rows.length;
      return t("status.processing", { percent }) + (count ? ` · ${tn("segments", count)}` : "");
    }
    default:
      return t(`status.${job.status}`);
  }
}

async function poll() {
  const id = state.job.id;
  // Only the segments not rendered yet: a 2-hour file must not resend its whole list each second.
  const fresh = await api(`/transcriptions/${id}?segments_from=${state.rows.length}`);
  if (!fresh) return; // The error is shown; a deleted or expired job ends the loop.
  if (!state.job || state.job.id !== id) return; // Deleted or replaced while the request was in flight.
  render(fresh);
}

export async function cancelJob() {
  clearTimeout(pollTimer);
  closeStream(); // render() below reopens it if the job is still stopping
  const fresh = await api(`/transcriptions/${state.job.id}/cancel`, { method: "POST" });
  render(fresh || state.job);
}

export async function deleteJob() {
  clearTimeout(pollTimer);
  closeStream();
  const id = state.job.id;
  const gone = await api(`/transcriptions/${id}`, { method: "DELETE" });
  if (!gone) return;
  releaseMedia();
  setRows([], []);
  state.job = null;
  forgetJob(id);
  $("job").hidden = true;
  $("empty").hidden = false;
  clearError();
}
