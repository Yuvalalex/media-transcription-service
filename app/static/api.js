// API client and the error banner. Every failure reaches the user through showError.
import { $ } from "./dom.js";
import { t } from "./i18n.js";

export const API = "/api/v1";

export function showError(message, requestId) {
  $("error-message").textContent = message;
  $("error-request-id").textContent = requestId ? t("requestId", { id: requestId }) : "";
  $("error").hidden = false;
}

export function clearError() {
  $("error").hidden = true;
}

export function showEnvelope(body, fallback) {
  const err = body && body.error;
  showError(err && err.message ? err.message : fallback, err && err.request_id);
}

// {ok, status, body}; status 0 means the network failed. Callers decide what to show.
export async function request(path, options) {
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

export function showFailure(res) {
  if (res.status === 0) showError(t("err.network"));
  else showEnvelope(res.body, t("err.request", { status: res.status }));
}

export async function api(path, options) {
  const res = await request(path, options);
  if (!res.ok) {
    showFailure(res);
    return null;
  }
  return res.body || {};
}
