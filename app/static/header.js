// Header controls: the theme switch and the model status chip and banner (first start downloads the model).
import { $ } from "./dom.js";
import { t } from "./i18n.js";
import { showError } from "./api.js";

// ---------- theme ----------

export const THEMES = ["system", "light", "dark"];

export function storedTheme() {
  try {
    const value = localStorage.getItem("theme");
    return THEMES.includes(value) ? value : "system";
  } catch {
    // Storage can be blocked (privacy mode): the theme then just follows the OS for this visit.
    return "system";
  }
}

export function applyTheme(theme) {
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

// ---------- model status ----------

const MODEL_STATUS_POLL_MS = 3000;
let chip = { state: "loading", key: "model.loading" };
let modelNotice = null; // {key, mb} of the banner on screen, or null

export function renderChip() {
  $("model-chip").dataset.state = chip.state;
  $("model-chip").textContent = t(chip.key);
  $("model-chip").title = t(chip.key); // the dot-only phone layout hides the text
}

function setChip(state, key) {
  chip = { state, key };
  renderChip();
}

export function renderModelNotice() {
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
export async function checkModelStatus() {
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
