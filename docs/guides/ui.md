# Web UI

Three static files in `app/static/` (ADR 0008): `index.html`, `app.js`, `styles.css`. FastAPI serves the page at `/` and the files under `/static/*`. No build step, no framework, no CDN.

## What it does

1. Loads `GET /api/v1/config`: fills the language select, the file `accept` list and the limit hint. No limit is duplicated in JS.
2. Checks extension and size client-side, then uploads with `XMLHttpRequest` (only XHR reports upload progress) to `POST /api/v1/transcriptions`.
3. Shows the player (the local file) and the segment list as soon as the upload is accepted. Polls `GET /api/v1/transcriptions/{id}?segments_from=N` every 1 s while processing (2 s while queued), with N = segments already rendered, and appends only the new ones (ADR 0017). It follows the newest segment only if the reader is already near the bottom.
4. On `completed`: the final segments replace the live ones in one swap; download links from `links.download` (TXT / SRT / VTT / JSON as one button group) and a "Copy text" button (segments joined by newlines, "Copied" in an `aria-live` span); `#meta` is a row of labelled stats: Language / Model / Length / Speed (RTF) / unsure-word count / "From cache".
5. Playback uses `URL.createObjectURL` of the file the user picked. The server has no media endpoint, so a page reload loses the player and the job view.
6. Each word is a `<span>` with `data-start`/`data-end`. A `requestAnimationFrame` loop while playing, plus `timeupdate`/`seeked`/`pause`, marks the current segment (`.current`, `aria-current`) and word (`.word.current`); the segment is found by binary search. Clicking a word seeks to it; clicking the time button or the rest of a segment seeks to the segment start. "Follow playback" keeps the current segment in view.
7. Words with probability below `config.low_confidence_word_probability` get `.low` (wavy amber underline, `title` "Confidence 20%"). "Highlight unsure words" toggles `.plain` on the list.
8. On page load it polls `GET /ready` every 3 s (plain `fetch`: a 503 there is expected). While `model_loading` a `role="status"` banner says the model is loading, with `downloaded_mb` when above 0; the form stays usable because uploads queue (ADR 0009). `low_disk` shows a warning and keeps polling; `model_failed` shows the error box and stops; 200 hides the banner and stops.
9. The list gets `dir` and `lang` from `transcript.language` (or `requested_language` while processing; `dir="auto"` if neither), using `config.rtl_languages`. Styles use logical properties, so the time column sits on the start side in RTL.

10. Layout: header bar (wordmark, model chip Ready / Loading model… / Model failed / Low disk from the same `/ready` poll, theme toggle), then a two-column grid from 960px (sticky "New transcription" panel, job panel) that stacks below. `#empty` shows until a job starts; `#job` shows after. While queued, before the first segment, three skeleton lines show.
11. Theme: System / Light / Dark cycles on the header button, saved in `localStorage` key `theme` and applied as `data-theme` on `<html>` (none = follow the OS). Colours are `light-dark()` custom properties in `:root`, so there is one palette block, not two.
12. Upload: a drop on any part of the page is accepted (full-page overlay while dragging files). A chosen file shows as a chip (name, KB/MB, "Remove file"). The file input has no `required`: `app.js` validates and shows the error, which the "Dismiss" button hides.
13. Confidence timeline (`#timeline`, `role="img"`, label like "8 segments, 3 need checking"): one slice per segment, `flex-grow` = duration (set through CSSOM, so the CSP allows it), amber if the segment has flags or a low-confidence word, plus a playhead. Gaps between segments are not drawn. Clicking a slice seeks to that segment; slices are `aria-hidden` because the segment list is the keyboard path. It grows with live segments and is rebuilt on the final swap.

API errors show `error.message` and `error.request_id` in one `role="alert"` box with a "Dismiss" button.

## Security rules (keep them)

- All API and user text reaches the DOM through `textContent` or element properties. `tests/integration/test_ui.py` fails if `app.js` contains `innerHTML`, `outerHTML`, `insertAdjacentHTML`, `document.write` or `eval(`.
- Transcript text carries `dir="auto"` (Hebrew is RTL). Do not use physical `left`/`right` in `styles.css`.
- Never assign API or user text to `src` or `href` except the `links.download` anchors; the one `createObjectURL` line stays as it is (CodeQL alert #20 is a known false positive).
- Animations (new segment, progress shimmer, skeleton pulse) are off under `prefers-reduced-motion`.
- `SecurityHeadersMiddleware` (`app/api/middleware.py`) sets `X-Content-Type-Options: nosniff` and `Referrer-Policy: no-referrer` on every response, and the CSP on `/` only. `/docs` stays without CSP because Swagger UI needs inline scripts and a CDN.
- The CSP forbids inline script and style: no `<script>` body, no `style=` attribute, no `onclick=`. Put code in `app.js` and rules in `styles.css`.
- Download links use the server's `Content-Disposition`; filenames shown to the user are display-only.

## Tests

`tests/integration/test_ui.py` checks served files, headers and the forbidden sinks. `tests/browser/test_live_transcript.py` (`make browser`, CI job `browser`) runs a real server with `FakeEngine` and drives headless Chromium: segments appear while processing, clicking a word or a time button seeks the player, low-confidence words and their toggle, `dir`/`lang` for Hebrew and English, and no console errors in a full run. Set `UI_SHOTS=<dir>` to save screenshots. `tests/browser/test_ui_polish.py` covers the theme toggle and its persistence, the model chip, the file chip and Remove, error Dismiss, the confidence timeline (one slice per segment, click seeks), the empty state, Copy text (real clipboard) and no horizontal overflow at 390px. Shared fixtures (server, browser, page, media) live in `tests/browser/conftest.py`. `tests/browser/test_model_loading.py` starts a server whose model takes 6 s to load and checks the banner shows, the form stays enabled, and the banner hides once ready.

Not covered: the banner's MB line, `model_failed` and `low_disk` texts, drag-and-drop and the full-page overlay, XHR upload progress and its percentage, video files, how dark mode looks (only the `data-theme` attribute is tested), the playhead position, the skeleton lines, a first-paint flash of the wrong theme (the script is deferred), auto-scroll behaviour, and the real Whisper output. Check those by hand with `make up`.
