# 0008. Plain static HTML UI

Status: Accepted (2026-12-15)

## Decision
Three static files (`index.html`, `app.js`, `styles.css`) served by FastAPI at `/`. No framework, no build step. Limits come from `GET /api/v1/config`, so no number is duplicated in JS. Text is rendered with `textContent` only, segments with `dir="auto"`, and a CSP allows same-origin scripts only.

## Consequences
Zero front-end toolchain for the reviewer. Richer UI features (synced player, live segments) are plain JS on the same files.
