# Web UI

Three static files in `app/static/` (ADR 0008): `index.html`, `app.js`, `styles.css`. FastAPI serves the page at `/` and the files under `/static/*`. No build step, no framework, no CDN.

## What it does

1. Loads `GET /api/v1/config`: fills the language select, the file `accept` list and the limit hint. No limit is duplicated in JS.
2. Checks extension and size client-side, then uploads with `XMLHttpRequest` (only XHR reports upload progress) to `POST /api/v1/transcriptions`.
3. Polls `GET /api/v1/transcriptions/{id}` every 2 s until a terminal status. Shows status, queue position, progress and `partial_segments`.
4. On `completed`: segments with timestamps, download links from `links.download`, language / model / RTF / `cached_from` line.
5. Playback uses `URL.createObjectURL` of the file the user picked. The server has no media endpoint, so a page reload loses the player and the job view.
6. Clicking a segment seeks the player; `timeupdate` marks the current segment.

API errors show `error.message` and `error.request_id` in one `role="alert"` box.

## Security rules (keep them)

- All API and user text reaches the DOM through `textContent` or element properties. `tests/integration/test_ui.py` fails if `app.js` contains `innerHTML`, `outerHTML`, `insertAdjacentHTML`, `document.write` or `eval(`.
- Transcript text carries `dir="auto"` (Hebrew is RTL).
- `SecurityHeadersMiddleware` (`app/api/middleware.py`) sets `X-Content-Type-Options: nosniff` and `Referrer-Policy: no-referrer` on every response, and the CSP on `/` only. `/docs` stays without CSP because Swagger UI needs inline scripts and a CDN.
- The CSP forbids inline script and style: no `<script>` body, no `style=` attribute, no `onclick=`. Put code in `app.js` and rules in `styles.css`.
- Download links use the server's `Content-Disposition`; filenames shown to the user are display-only.

## Not covered by automated tests

Browser behaviour (drag-and-drop, XHR progress, seeking, highlighting) has no test: the suite checks served files and headers only. Check it by hand with `make up`.
