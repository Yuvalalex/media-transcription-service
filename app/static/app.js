// Plain-JS UI (ADR 0008). Every string from the API or the user reaches the DOM through
// textContent, never as markup. See docs/guides/ui.md.
"use strict";

const API = "/api/v1";
const POLL_QUEUED_MS = 2000;
const POLL_PROCESSING_MS = 1000;
const NEAR_BOTTOM_PX = 120;
const SEEK_STEP_SEC = 5;
const HISTORY_MAX = 20;
const HISTORY_CONCURRENCY = 3;
const HISTORY_TICK_MS = 30000;
const TERMINAL = new Set(["completed", "failed", "cancelled"]);

// ---------- strings (English and Hebrew) ----------

// Static text carries data-i18n / data-i18n-aria / data-i18n-title / data-i18n-placeholder in
// index.html; everything built in JS goes through t() and tn(). Server messages are shown as sent.
// `{name}` marks a variable; `key_one` / `key_other` are plural forms picked by tn().
const STRINGS = {
  en: {
    "title": "Transcribe",
    "brand": "Transcribe",
    "model.loading": "Loading model…",
    "model.ready": "Ready",
    "model.failed": "Model failed",
    "model.lowDisk": "Low disk",
    "model.loadingText":
      "Loading the transcription model… The first start downloads it once (about 3 GB) and can " +
      "take several minutes. You can upload now: your file waits in the queue.",
    "model.lowDiskText": "The server is low on disk space; new uploads may be refused.",
    "model.downloaded": "Downloaded so far: {mb} MB",
    "model.failedError": "The transcription model failed to load. Check the server logs (make logs).",
    "theme.system": "System",
    "theme.light": "Light",
    "theme.dark": "Dark",
    "theme.aria": "Theme: {name}. Switch to {next}",
    "shortcuts.open": "Keyboard shortcuts",
    "close": "Close",
    "key.space": "Space",
    "sc.play": "Play or pause",
    "sc.back": "Back 5 seconds",
    "sc.forward": "Forward 5 seconds",
    "sc.next": "Next or previous match",
    "sc.help": "Show this list",
    "dismiss": "Dismiss",
    "requestId": "Request ID: {id}",
    "new": "New transcription",
    "drop.title": "Drop audio or video here",
    "drop.sub": "or choose a file",
    "drop.overlay": "Drop to add the file",
    "file.remove": "Remove file",
    "advanced": "Advanced",
    "advanced.hint": "Optional. Leave empty and the service detects the language and figures out the rest.",
    "language": "Language",
    "auto": "Auto-detect",
    "hotwords": "Context / special words (optional)",
    "hotwords.placeholder": "Names, acronyms and terms, e.g. Verbatim, GIS, ArcGIS",
    "terms.save": "Save terms",
    "terms.list": "Saved terms",
    "terms.add": "Add {term}",
    "terms.remove": "Remove {term}",
    "record": "Record",
    "record.stop": "Stop",
    "record.denied": "Microphone access was denied. Allow it in the browser settings and try again.",
    "record.unavailable": "This browser cannot record from a microphone.",
    "record.failed": "Recording failed. Check the microphone and try again.",
    "submit": "Transcribe",
    "upload.progress": "Upload progress",
    "limits": "Up to {mb} MB and {min} min. Formats: {formats}.",
    "empty.title": "Your transcript appears here",
    "empty.body": "Segments show up live while the file is transcribed. Click any word to play from it.",
    "cancel": "Cancel",
    "delete": "Delete",
    "job.progress": "Transcription progress",
    "download": "Download",
    "copy": "Copy text",
    "copied": "Copied",
    "speed": "Speed",
    "follow": "Follow playback",
    "unsure": "Highlight unsure words",
    "playback.note": "Playback is available only in the tab you uploaded from",
    "find": "Find in transcript",
    "find.count_one": "{n} match",
    "find.count_other": "{n} matches",
    "find.none": "No matches",
    "recent": "Recent",
    "history.empty": "No transcriptions yet",
    "hstatus.queued": "Queued",
    "hstatus.processing": "Transcribing",
    "hstatus.completed": "Done",
    "hstatus.failed": "Failed",
    "hstatus.cancelled": "Cancelled",
    "hstatus.unavailable": "Unavailable",
    "status.queued": "Queued",
    "status.queuedAt": "Queued (position {n})",
    "status.processing": "Transcribing: {percent}%",
    "status.completed": "Done",
    "status.failed": "Failed",
    "status.cancelled": "Cancelled",
    "segments_one": "{n} segment",
    "segments_other": "{n} segments",
    "timeline.none": "none need checking",
    "timeline.need_one": "{n} needs checking",
    "timeline.need_other": "{n} need checking",
    "meta.language": "Language",
    "meta.model": "Model",
    "meta.length": "Length",
    "meta.rtf": "Speed (RTF)",
    "meta.check": "Needs checking",
    "meta.checkValue_one": "{n} unsure word",
    "meta.checkValue_other": "{n} unsure words",
    "meta.source": "Source",
    "meta.cache": "From cache",
    "speed.done": "Done in {sec} s",
    "speed.rtf": "{x}× real time",
    "speed.first": "first words in {sec} s",
    "speed.models": "models: {list}",
    "seg.model": "Model: {model}",
    "routed.requested": "requested",
    "routed.detected": "detected",
    "seg.play": "Play from here",
    "seg.confidence": "Confidence {percent}%",
    "flag.possible_hallucination": "possible hallucination",
    "flag.low_confidence": "low confidence",
    "flag.possible_hallucination.hint":
      "The model may have invented this text (silence, noise or repetition).",
    "flag.low_confidence.hint": "The model was unsure about this segment. Check it against the audio.",
    "err.chooseFile": "Choose a file first.",
    "err.noConfig": "The service configuration has not loaded yet. Reload the page.",
    "err.type": "Unsupported file type. Use one of: {list}.",
    "err.size": "The file is larger than the {mb} MB limit.",
    "err.empty": "The file is empty.",
    "err.network": "Could not reach the service. Check your connection and try again.",
    "err.request": "Request failed (HTTP {status}).",
    "err.uploadNetwork": "The upload failed. Check your connection and try again.",
    "err.upload": "The upload failed (HTTP {status}).",
    "err.jobFailed": "The transcription failed.",
    "err.copy": "Could not copy the text. Allow clipboard access or download a file instead.",
  },
  he: {
    "title": "תמלול",
    "brand": "תמלול",
    "model.loading": "טוען מודל…",
    "model.ready": "מוכן",
    "model.failed": "המודל נכשל",
    "model.lowDisk": "שטח דיסק נמוך",
    "model.loadingText":
      "טוען את מודל התמלול… בהפעלה הראשונה המודל יורד פעם אחת (כ-3 GB) וזה עלול לקחת כמה דקות. " +
      "אפשר להעלות קובץ כבר עכשיו: הוא ימתין בתור.",
    "model.lowDiskText": "בשרת נותר מעט שטח דיסק; ייתכן שהעלאות חדשות יידחו.",
    "model.downloaded": "ירדו עד כה: {mb} MB",
    "model.failedError": "טעינת מודל התמלול נכשלה. בדקו את יומני השרת (make logs).",
    "theme.system": "מערכת",
    "theme.light": "בהיר",
    "theme.dark": "כהה",
    "theme.aria": "ערכת נושא: {name}. מעבר ל{next}",
    "shortcuts.open": "קיצורי מקלדת",
    "close": "סגירה",
    "key.space": "רווח",
    "sc.play": "ניגון או השהיה",
    "sc.back": "אחורה 5 שניות",
    "sc.forward": "קדימה 5 שניות",
    "sc.next": "התוצאה הבאה או הקודמת",
    "sc.help": "הצגת הרשימה הזו",
    "dismiss": "הסתרה",
    "requestId": "מזהה בקשה: {id}",
    "new": "תמלול חדש",
    "drop.title": "גררו לכאן קובץ אודיו או וידאו",
    "drop.sub": "או בחרו קובץ",
    "drop.overlay": "שחררו כדי להוסיף את הקובץ",
    "file.remove": "הסרת הקובץ",
    "advanced": "מתקדם",
    "advanced.hint": "רשות. אפשר להשאיר ריק והשירות יזהה את השפה ויסדר את השאר.",
    "language": "שפה",
    "auto": "זיהוי אוטומטי",
    "hotwords": "הקשר / מילים מיוחדות (רשות)",
    "hotwords.placeholder": "שמות, ראשי תיבות ומונחים, למשל: ורבטים, GIS, ArcGIS",
    "terms.save": "שמירת מונחים",
    "terms.list": "מונחים שמורים",
    "terms.add": "הוספת {term}",
    "terms.remove": "הסרת {term}",
    "record": "הקלטה",
    "record.stop": "עצירה",
    "record.denied": "הגישה למיקרופון נחסמה. אפשרו אותה בהגדרות הדפדפן ונסו שוב.",
    "record.unavailable": "הדפדפן הזה לא יכול להקליט מהמיקרופון.",
    "record.failed": "ההקלטה נכשלה. בדקו את המיקרופון ונסו שוב.",
    "submit": "תמלול",
    "upload.progress": "התקדמות ההעלאה",
    "limits": "עד {mb} MB ו-{min} דקות. פורמטים: {formats}.",
    "empty.title": "התמלול יופיע כאן",
    "empty.body": "קטעים מופיעים בזמן אמת בזמן שהקובץ מתומלל. לחצו על מילה כדי לנגן משם.",
    "cancel": "ביטול",
    "delete": "מחיקה",
    "job.progress": "התקדמות התמלול",
    "download": "הורדה",
    "copy": "העתקת טקסט",
    "copied": "הועתק",
    "speed": "מהירות",
    "follow": "מעקב אחרי הניגון",
    "unsure": "הדגשת מילים לא בטוחות",
    "playback.note": "הניגון זמין רק בלשונית שממנה הקובץ הועלה",
    "find": "חיפוש בתמלול",
    "find.count_one": "תוצאה אחת",
    "find.count_other": "{n} תוצאות",
    "find.none": "אין תוצאות",
    "recent": "אחרונים",
    "history.empty": "עדיין אין תמלולים",
    "hstatus.queued": "בתור",
    "hstatus.processing": "מתמלל",
    "hstatus.completed": "הושלם",
    "hstatus.failed": "נכשל",
    "hstatus.cancelled": "בוטל",
    "hstatus.unavailable": "לא זמין",
    "status.queued": "בתור",
    "status.queuedAt": "בתור (מקום {n})",
    "status.processing": "מתמלל: {percent}%",
    "status.completed": "הושלם",
    "status.failed": "נכשל",
    "status.cancelled": "בוטל",
    "segments_one": "קטע אחד",
    "segments_other": "{n} קטעים",
    "timeline.none": "אין קטעים לבדיקה",
    "timeline.need_one": "קטע אחד דורש בדיקה",
    "timeline.need_other": "{n} קטעים דורשים בדיקה",
    "meta.language": "שפה",
    "meta.model": "מודל",
    "meta.length": "משך",
    "meta.rtf": "מהירות (RTF)",
    "meta.check": "דורש בדיקה",
    "meta.checkValue_one": "מילה אחת לא בטוחה",
    "meta.checkValue_other": "{n} מילים לא בטוחות",
    "meta.source": "מקור",
    "meta.cache": "ממטמון",
    "speed.done": "הסתיים תוך {sec} שנ׳",
    "speed.rtf": "פי {x} ממהירות אמת",
    "speed.first": "המילים הראשונות אחרי {sec} שנ׳",
    "speed.models": "מודלים: {list}",
    "seg.model": "מודל: {model}",
    "routed.requested": "לפי בקשה",
    "routed.detected": "זוהתה",
    "seg.play": "ניגון מכאן",
    "seg.confidence": "ביטחון {percent}%",
    "flag.possible_hallucination": "הזיה אפשרית",
    "flag.low_confidence": "ביטחון נמוך",
    "flag.possible_hallucination.hint":
      "ייתכן שהמודל המציא את הטקסט הזה (שקט, רעש או חזרה).",
    "flag.low_confidence.hint": "המודל לא היה בטוח לגבי הקטע הזה. בדקו אותו מול ההקלטה.",
    "err.chooseFile": "בחרו קובץ קודם.",
    "err.noConfig": "תצורת השירות עדיין לא נטענה. טענו את הדף מחדש.",
    "err.type": "סוג הקובץ לא נתמך. השתמשו באחד מאלה: {list}.",
    "err.size": "הקובץ גדול ממגבלת {mb} MB.",
    "err.empty": "הקובץ ריק.",
    "err.network": "לא ניתן להגיע לשירות. בדקו את החיבור ונסו שוב.",
    "err.request": "הבקשה נכשלה (HTTP {status}).",
    "err.uploadNetwork": "ההעלאה נכשלה. בדקו את החיבור ונסו שוב.",
    "err.upload": "ההעלאה נכשלה (HTTP {status}).",
    "err.jobFailed": "התמלול נכשל.",
    "err.copy": "לא ניתן להעתיק את הטקסט. אפשרו גישה ללוח או הורידו קובץ.",
  },
};

const LANGS = ["en", "he"];
let lang = "en";

function t(key, vars = {}) {
  const text = STRINGS[lang][key] ?? STRINGS.en[key] ?? key;
  return text.replace(/\{(\w+)\}/g, (match, name) => (name in vars ? vars[name] : match));
}

// Plural form by the language's own rules; `key_other` is the fallback.
function tn(key, n, vars = {}) {
  const form = `${key}_${new Intl.PluralRules(lang).select(n)}`;
  return t(form in STRINGS[lang] ? form : `${key}_other`, { n, ...vars });
}

function storedLang() {
  try {
    const value = localStorage.getItem("ui-lang");
    if (LANGS.includes(value)) return value;
  } catch {
    // Storage can be blocked (privacy mode): fall through to the browser language.
  }
  return (navigator.language || "").toLowerCase().startsWith("he") ? "he" : "en";
}

function applyStatic() {
  for (const node of document.querySelectorAll("[data-i18n]")) node.textContent = t(node.dataset.i18n);
  for (const node of document.querySelectorAll("[data-i18n-aria]")) {
    node.setAttribute("aria-label", t(node.dataset.i18nAria));
  }
  for (const node of document.querySelectorAll("[data-i18n-title]")) node.title = t(node.dataset.i18nTitle);
  for (const node of document.querySelectorAll("[data-i18n-placeholder]")) {
    node.placeholder = t(node.dataset.i18nPlaceholder);
  }
}

const $ = (id) => document.getElementById(id);

// Keeps a Latin list (file extensions) in one piece inside right-to-left text.
const ltr = (text) => `⁦${text}⁩`;

let config = null;
let job = null;
let pollTimer = null;
let stream = null; // EventSource of the job on screen while it is queued or processing (ADR 0019)
let streamFailedFor = null; // id of a job whose stream broke: it is polled instead
let mediaUrl = null;
let player = null;
// One entry per rendered segment, sorted by start: {item, start, end, words: [{node, start, end}]}.
let rows = [];
let currentRow = -1;
let currentWord = null;
let frame = null;
let chip = { state: "loading", key: "model.loading" };
let modelNotice = null; // {key, mb} of the banner on screen, or null

const reducedMotion = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

// ---------- theme ----------

const THEMES = ["system", "light", "dark"];

function storedTheme() {
  try {
    const value = localStorage.getItem("theme");
    return THEMES.includes(value) ? value : "system";
  } catch {
    // Storage can be blocked (privacy mode): the theme then just follows the OS for this visit.
    return "system";
  }
}

function applyTheme(theme) {
  const root = document.documentElement;
  if (theme === "system") root.removeAttribute("data-theme");
  else root.dataset.theme = theme;
  const next = THEMES[(THEMES.indexOf(theme) + 1) % THEMES.length];
  $("theme-label").textContent = t(`theme.${theme}`);
  $("theme-toggle").setAttribute(
    "aria-label",
    t("theme.aria", { name: t(`theme.${theme}`), next: t(`theme.${next}`) }),
  );
  try {
    if (theme === "system") localStorage.removeItem("theme");
    else localStorage.setItem("theme", theme);
  } catch {
    // Not persisted when storage is blocked; the choice still applies to this page.
  }
}

// ---------- UI language ----------

function applyLang(next) {
  lang = next;
  const root = document.documentElement;
  root.lang = lang;
  root.dir = lang === "he" ? "rtl" : "ltr";
  document.title = t("title");
  applyStatic();
  const other = lang === "he" ? "en" : "he";
  const toggle = $("lang-toggle");
  toggle.lang = other;
  toggle.setAttribute("aria-label", other === "he" ? "עברית" : "English");
  $("lang-label-long").textContent = other === "he" ? "עברית" : "English";
  $("lang-label-short").textContent = other === "he" ? "עב" : "EN";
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

// ---------- errors ----------

function showError(message, requestId) {
  $("error-message").textContent = message;
  $("error-request-id").textContent = requestId ? t("requestId", { id: requestId }) : "";
  $("error").hidden = false;
}

function clearError() {
  $("error").hidden = true;
}

function showEnvelope(body, fallback) {
  const err = body && body.error;
  showError(err && err.message ? err.message : fallback, err && err.request_id);
}

// {ok, status, body}; status 0 means the network failed. Callers decide what to show.
async function request(path, options) {
  let response;
  try {
    response = await fetch(API + path, options);
  } catch {
    return { ok: false, status: 0, body: null };
  }
  const text = await response.text();
  let body = null;
  try {
    body = text ? JSON.parse(text) : null;
  } catch {
    // Not JSON (e.g. a proxy error page): callers fall back to a status-based message.
  }
  return { ok: response.ok, status: response.status, body };
}

function showFailure(res) {
  if (res.status === 0) showError(t("err.network"));
  else showEnvelope(res.body, t("err.request", { status: res.status }));
}

async function api(path, options) {
  const res = await request(path, options);
  if (!res.ok) {
    showFailure(res);
    return null;
  }
  return res.body || {};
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
  renderLimits();
}

function renderLimits() {
  if (!config) return;
  $("limits").textContent = t("limits", {
    mb: config.limits.max_upload_mb,
    min: Math.round(config.limits.max_duration_sec / 60),
    formats: ltr(config.extensions.join(", ")),
  });
}

function chosenFile() {
  return $("file").files[0] || null;
}

function formatSize(bytes) {
  return bytes < 1024 * 1024
    ? `${Math.max(1, Math.round(bytes / 1024))} KB`
    : `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function setFile(file) {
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

function removeFile() {
  $("file").value = "";
  setFile(null);
  $("file").focus();
}

function fileProblem(file) {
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

function renderRecord() {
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

function toggleRecording() {
  if (recorder) recorder.stop();
  else startRecording();
}

// ---------- saved terms ----------

// TRADE-OFF: the dictionary lives in this browser's localStorage (no accounts, ADR 0010); production
// would keep it per user on the server (upgrade when accounts exist).
const TERMS_KEY = "hotwordsDictionary";
const TERMS_MAX = 40;
let terms = loadTerms();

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
function parseTerms(text) {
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

function storeTerms(list) {
  terms = list;
  try {
    localStorage.setItem(TERMS_KEY, JSON.stringify(terms));
  } catch {
    // Storage blocked or full: the terms still work until the page closes.
  }
  renderTerms();
}

function renderTerms() {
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
let historyStatus = new Map(); // job id -> API status, or "unavailable"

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

function rememberJob(body, file) {
  const entry = { id: body.id, name: file.name, size: file.size, created_at: new Date().toISOString() };
  saveHistory([entry, ...loadHistory().filter((old) => old.id !== body.id)].slice(0, HISTORY_MAX));
}

function forgetJob(id) {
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
  if (job && job.id === entry.id) button.setAttribute("aria-current", "true");
  return el("li", {}, button);
}

function renderHistory() {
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
async function refreshHistory() {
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

async function openJob(id) {
  if (job && job.id === id) return;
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

function startJob(body, file) {
  resetJob();
  setPlayback(true);

  // The user's own file plays back locally; the server has no media endpoint.
  // A browser-minted blob: URL over the file's bytes (slice copies nothing), never its name or text.
  mediaUrl = URL.createObjectURL(file.slice(0, file.size, file.type));
  player = file.type.startsWith("video/") ? $("video") : $("audio");
  player.src = mediaUrl;
  player.hidden = false;
  applyRate(); // loading a source resets playbackRate; defaultPlaybackRate survives it

  $("job-file").textContent = file.name;
  showJobPanel();
  rememberJob(body, file);
  render(body);
}

function render(next) {
  job = next;
  const terminal = TERMINAL.has(job.status);
  const percent = Math.round(job.progress * 100);
  $("cancel").hidden = terminal;
  $("job-progress-box").hidden = job.status !== "processing";
  $("job-progress").value = job.progress * 100;
  $("job-percent").textContent = `${percent}%`;
  applyDirection();

  if (job.status === "processing" && job.partial_segments) appendLive(job.partial_segments);
  $("skeleton").hidden = terminal || rows.length > 0;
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
  stream = new EventSource(`${API}/transcriptions/${id}/events?segments_from=${rows.length}`);
  stream.onmessage = (event) => {
    if (job && job.id === id) render(JSON.parse(event.data));
  };
  stream.onerror = () => {
    closeStream();
    if (!job || job.id !== id || TERMINAL.has(job.status)) return;
    streamFailedFor = id;
    poll();
  };
  return true;
}

function statusText() {
  switch (job.status) {
    case "queued":
      return job.queue_position ? t("status.queuedAt", { n: job.queue_position }) : t("status.queued");
    case "processing": {
      const percent = Math.round(job.progress * 100);
      const count = rows.length;
      return t("status.processing", { percent }) + (count ? ` · ${tn("segments", count)}` : "");
    }
    default:
      return t(`status.${job.status}`);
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
  closeStream(); // render() below reopens it if the job is still stopping
  const fresh = await api(`/transcriptions/${job.id}/cancel`, { method: "POST" });
  render(fresh || job);
}

async function deleteJob() {
  clearTimeout(pollTimer);
  closeStream();
  const id = job.id;
  const gone = await api(`/transcriptions/${id}`, { method: "DELETE" });
  if (!gone) return;
  releaseMedia();
  setRows([], []);
  job = null;
  forgetJob(id);
  $("job").hidden = true;
  $("empty").hidden = false;
  clearError();
}

// ---------- result ----------

function renderResult() {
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

function renderMeta() {
  const tr = job.transcript;
  const language = config.languages[tr.language] || tr.language;
  const routed = `routed.${tr.routed_by}`;
  const stats = [
    [t("meta.language"), `${language} (${routed in STRINGS.en ? t(routed) : tr.routed_by})`],
    [t("meta.model"), tr.model],
    [t("meta.length"), formatTime(tr.duration)],
  ];
  if (job.rtf != null) stats.push([t("meta.rtf"), String(job.rtf)]);
  const unsure = $("segments").querySelectorAll(".word.low").length;
  if (unsure) stats.push([t("meta.check"), tn("meta.checkValue", unsure)]);
  const nodes = stats.map(([label, value]) => stat(label, value));
  if (job.cached_from) nodes.push(stat(t("meta.source"), t("meta.cache"), "tag"));
  $("meta").replaceChildren(...nodes);
  renderSpeed();
}

// One quiet line: how fast this run was. Not for cache hits (nothing ran) or old transcripts.
function renderSpeed() {
  const line = $("run-speed");
  const metrics = job.transcript.metrics;
  if (job.cached_from || !job.processing_sec) {
    line.hidden = true;
    return;
  }
  const parts = [t("speed.done", { sec: Math.round(job.processing_sec) })];
  if (job.rtf) {
    const x = 1 / job.rtf;
    parts.push(t("speed.rtf", { x: x >= 10 ? Math.round(x) : x.toFixed(1) }));
  }
  if (metrics?.first_segment_sec != null) {
    parts.push(t("speed.first", { sec: metrics.first_segment_sec.toFixed(1) }));
  }
  const used = Object.entries(metrics?.models ?? {});
  if (used.length) parts.push(t("speed.models", { list: used.map(([m, n]) => `${m} ×${n}`).join(", ") }));
  line.textContent = parts.join(" · ");
  line.hidden = false;
}

function stat(label, value, className = "") {
  return el("div", { className: "stat" }, el("dt", { textContent: label }), el("dd", { textContent: value, className }));
}

let copiedTimer = null;

async function copyText() {
  const text = job.transcript.segments.map((segment) => segment.text.trim()).join("\n");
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

// ---------- segment list ----------

function setRows(newRows, items) {
  rows = newRows;
  currentRow = -1;
  currentWord = null;
  $("segments").replaceChildren(...items);
  for (const old of $("timeline").querySelectorAll(".slice")) old.remove();
  timelineTotal = 0;
  $("playhead").before(...rows.map((row, index) => sliceFor(row, index)));
  updateTimeline();
  runFind();
}

// ---------- confidence timeline ----------

// TRADE-OFF: one DOM node per segment, gaps between segments are not drawn; production would draw
// a canvas with time-proportional buckets (upgrade when 2-hour files make the strip slow).
let timelineTotal = 0;

function sliceFor(row, index) {
  row.weight = Math.max(row.end - row.start, 0.05);
  row.offset = timelineTotal;
  timelineTotal += row.weight;
  const slice = el("span", { className: row.unsure ? "slice unsure" : "slice" });
  slice.style.flexGrow = row.weight;
  slice.dataset.index = index;
  slice.setAttribute("aria-hidden", "true");
  return slice;
}

function updateTimeline() {
  const timeline = $("timeline");
  timeline.hidden = rows.length === 0;
  $("find-bar").hidden = rows.length === 0;
  const unsure = rows.filter((row) => row.unsure).length;
  const need = unsure === 0 ? t("timeline.none") : tn("timeline.need", unsure);
  timeline.setAttribute("aria-label", `${tn("segments", rows.length)}, ${need}`);
}

function movePlayhead(t) {
  if (!rows.length) return;
  const row = rows[startedRowAt(t)] || rows[0];
  const duration = row.end - row.start;
  const inside = duration > 0 ? Math.min(Math.max((t - row.start) / duration, 0), 1) : 0;
  $("playhead").style.insetInlineStart = `${((row.offset + inside * row.weight) / timelineTotal) * 100}%`;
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
  const first = rows.length;
  rows.push(...built.map((b) => b.row));
  list.append(...built.map((b) => b.item));
  $("playhead").before(...built.map((b, i) => sliceFor(b.row, first + i)));
  updateTimeline();
  runFind();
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
    node.dataset.probability = word.probability;
    node.title = t("seg.confidence", { percent: Math.round(word.probability * 100) });
  }
  return node;
}

function flagBadge(flag) {
  const key = `flag.${flag}`;
  const known = key in STRINGS.en;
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
  if (segment.model) {
    item.dataset.model = segment.model;
    item.title = t("seg.model", { model: segment.model });
  }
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
function relabelSegments() {
  for (const node of $("segments").querySelectorAll(".time")) node.title = t("seg.play");
  for (const node of $("segments").querySelectorAll(".segment[data-model]")) {
    node.title = t("seg.model", { model: node.dataset.model });
  }
  for (const node of $("segments").querySelectorAll(".word.low")) {
    node.title = t("seg.confidence", { percent: Math.round(Number(node.dataset.probability) * 100) });
  }
  for (const badge of $("segments").querySelectorAll(".badge")) badge.replaceWith(flagBadge(badge.dataset.flag));
}

function seekTo(seconds) {
  if (!player) return;
  player.currentTime = seconds;
  player.play().catch(() => {
    // Autoplay can be refused before a user gesture; the seek itself still happened.
  });
  syncPlayback();
}

// ---------- find in transcript ----------

let matches = []; // word nodes, in reading order
let activeMatch = -1;

// Case- and diacritics-insensitive (also drops Hebrew niqqud, which are combining marks).
const fold = (text) => text.normalize("NFD").replace(/\p{M}/gu, "").toLocaleLowerCase();

function runFind() {
  const kept = matches[activeMatch];
  for (const node of $("segments").querySelectorAll(".word.match")) node.classList.remove("match", "active");
  matches = [];
  const query = fold($("find").value.trim());
  if (query) {
    for (const row of rows) {
      for (const word of row.words) {
        if (!fold(word.node.textContent).includes(query)) continue;
        word.node.classList.add("match");
        matches.push(word.node);
      }
    }
  }
  activeMatch = matches.indexOf(kept);
  if (activeMatch >= 0) matches[activeMatch].classList.add("active");
  renderFindCount();
}

function renderFindCount() {
  const typed = $("find").value.trim() !== "";
  $("find-count").textContent = !typed ? "" : matches.length ? tn("find.count", matches.length) : t("find.none");
}

function stepMatch(delta) {
  if (!matches.length) return;
  if (activeMatch >= 0) matches[activeMatch].classList.remove("active");
  const count = matches.length;
  activeMatch = activeMatch < 0 ? (delta > 0 ? 0 : count - 1) : (activeMatch + delta + count) % count;
  const node = matches[activeMatch];
  node.classList.add("active");
  node.scrollIntoView({ block: "center", behavior: reducedMotion() ? "auto" : "smooth" });
}

// ---------- playback sync ----------

// Last row whose start <= t, if t is still before its end. Lists can hold thousands of segments.
function startedRowAt(t) {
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

function rowIndexAt(t) {
  const found = startedRowAt(t);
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
  movePlayhead(t);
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

// ---------- playback speed ----------

const RATE_KEY = "playbackRate";

function storedRate() {
  try {
    const value = localStorage.getItem(RATE_KEY);
    if ([...$("speed").options].some((option) => option.value === value)) return value;
  } catch {
    // Storage can be blocked: normal speed.
  }
  return "1";
}

// Both players, so whichever one the next job uses already runs at the chosen speed.
function applyRate() {
  const rate = Number($("speed").value);
  for (const id of ["audio", "video"]) $(id).defaultPlaybackRate = $(id).playbackRate = rate;
}

function setRate() {
  try {
    localStorage.setItem(RATE_KEY, $("speed").value);
  } catch {
    // Storage blocked: the speed holds until the page closes.
  }
  applyRate();
}

// ---------- keyboard shortcuts ----------

let shortcutsOpener = null;

function openShortcuts() {
  const dialog = $("shortcuts");
  if (dialog.open) return;
  shortcutsOpener = document.activeElement;
  dialog.showModal();
}

function togglePlayback() {
  if (player.paused) {
    player.play().catch(() => {
      // Autoplay can be refused before a user gesture; the next key press is one.
    });
  } else {
    player.pause();
  }
}

function seekBy(seconds) {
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
  const playable = player && player.src;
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

// ---------- wiring ----------

function wire() {
  applyTheme(storedTheme()); // First: applyLang re-applies the current theme to relabel it.
  applyLang(storedLang());
  $("lang-toggle").addEventListener("click", () => setLang(lang === "he" ? "en" : "he"));
  $("theme-toggle").addEventListener("click", () => {
    const current = document.documentElement.dataset.theme || "system";
    applyTheme(THEMES[(THEMES.indexOf(current) + 1) % THEMES.length]);
  });
  $("error-dismiss").addEventListener("click", clearError);

  document.addEventListener("keydown", onKey);
  $("shortcuts-open").addEventListener("click", openShortcuts);
  $("shortcuts-close").addEventListener("click", () => $("shortcuts").close());
  $("shortcuts").addEventListener("close", () => {
    if (shortcutsOpener && shortcutsOpener.isConnected) shortcutsOpener.focus();
    shortcutsOpener = null;
  });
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
    if (slice) seekTo(rows[Number(slice.dataset.index)].start);
  });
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

function renderChip() {
  $("model-chip").dataset.state = chip.state;
  $("model-chip").textContent = t(chip.key);
  $("model-chip").title = t(chip.key); // the dot-only phone layout hides the text
}

function setChip(state, key) {
  chip = { state, key };
  renderChip();
}

function renderModelNotice() {
  $("model-status").hidden = !modelNotice;
  if (!modelNotice) return;
  $("model-status-text").textContent = t(modelNotice.key);
  $("model-status-progress").textContent =
    modelNotice.mb > 0 ? t("model.downloaded", { mb: modelNotice.mb }) : "";
}

function showModelNotice(key, mb) {
  modelNotice = { key, mb };
  renderModelNotice();
}

// /ready is outside /api/v1 and answers 503 while loading, which is expected here, not an error.
async function checkModelStatus() {
  let again = true;
  try {
    const response = await fetch("/ready");
    const body = await response.json().catch(() => ({}));
    if (response.ok) {
      modelNotice = null;
      renderModelNotice();
      setChip("ready", "model.ready");
      again = false;
    } else if (body.reason === "model_failed") {
      modelNotice = null;
      renderModelNotice();
      setChip("failed", "model.failed");
      showError(t("model.failedError"));
      again = false;
    } else if (body.reason === "low_disk") {
      setChip("warn", "model.lowDisk");
      showModelNotice("model.lowDiskText", 0);
    } else if (body.reason === "model_loading") {
      setChip("loading", "model.loading");
      showModelNotice("model.loadingText", body.downloaded_mb);
    }
  } catch {
    // The server is restarting or unreachable: keep polling quietly.
  }
  if (again) setTimeout(checkModelStatus, MODEL_STATUS_POLL_MS);
}

wire();
loadConfig();
checkModelStatus();
refreshHistory();
