# Web UI

Plain static files in `app/static/` (ADR 0008): `index.html`, `styles.css` and native ES modules (`<script type="module">`, no bundler), one job per file. `main.js` is the entry: it wires events and re-renders on a language change. `strings.js` (texts), `i18n.js` (`t` / `tn`), `dom.js` (helpers), `state.js` (`config`, `job`, `player`, `rows` shared across modules), `api.js` (requests, error banner), `header.js` (theme, model status), `upload.js` (config, file, upload, microphone), `history.js` (saved terms, Recent), `job.js` (job lifecycle, SSE and polling), `transcript.js` (segments, result), `timeline.js`, `find.js`, `playback.js` (sync, speed), `shortcuts.js`. Imports have no cycles; only `main.js` imports everything. FastAPI serves the page at `/` and the files under `/static/*`. No build step, no framework, no CDN.

In plain words: the page is a small program that runs in the browser. It asks the server which limits apply, uploads your file, then asks "any news?" every second or two. Each answer carries only the new text, so the transcript grows on screen while the server is still working. When the job is done you can download it, click any word to jump the audio to that moment, and see which words the model was unsure about.

```mermaid
sequenceDiagram
    participant B as Browser page
    participant S as Server
    B->>S: GET /api/v1/config
    S-->>B: limits, languages, formats
    loop every 3 s until ready
        B->>S: GET /ready
        S-->>B: 503 model_loading (banner shown), then 200 (banner hidden)
    end
    B->>S: POST /api/v1/transcriptions (XHR, upload progress)
    S-->>B: 202 job id, status queued
    loop every 2 s while queued, every 1 s while processing
        B->>S: GET /transcriptions/id?segments_from=N
        S-->>B: status and only the segments after N
    end
    B->>S: GET /transcriptions/id?segments_from=N
    S-->>B: status completed, full transcript, download links
    Note over B: final segments replace the live ones
```

The `/ready` loop runs from page load and stops on the first 200 (or on `model_failed`), so it can overlap the upload.

## What it does

1. Loads `GET /api/v1/config`: fills the language select, the file `accept` list and the limit hint. No limit is duplicated in JS.
2. Checks extension and size client-side, then uploads with `XMLHttpRequest` (only XHR reports upload progress) to `POST /api/v1/transcriptions`.
3. Shows the player (the local file) and the segment list as soon as the upload is accepted. Opens an `EventSource` on `GET /api/v1/transcriptions/{id}/events?segments_from=N` while the job is queued or processing, with N = segments already rendered, and appends only the new ones (ADR 0019). If the stream errors before a terminal status, or the browser has no `EventSource`, it closes the stream and polls `GET /api/v1/transcriptions/{id}?segments_from=N` instead: every 1 s while processing, 2 s while queued (ADR 0017). It follows the newest segment only if the reader is already near the bottom.
4. On `completed`: the final segments replace the live ones in one swap; download links from `links.download` (TXT / SRT / VTT / JSON as one button group) and a "Copy text" button (segments joined by newlines, "Copied" in an `aria-live` span); `#meta` is a row of labelled stats: Language / Model / Length / Speed (RTF) / unsure-word count / "From cache".
5. Playback uses `URL.createObjectURL` of the file the user picked. The server has no media endpoint, so a page reload loses the player and the job view.
6. Each word is a `<span>` with `data-start`/`data-end`. A `requestAnimationFrame` loop while playing, plus `timeupdate`/`seeked`/`pause`, marks the current segment (`.current`, `aria-current`) and word (`.word.current`); the segment is found by binary search. Clicking a word seeks to it; clicking the time button or the rest of a segment seeks to the segment start. "Follow playback" keeps the current segment in view.
7. Words with probability below `config.low_confidence_word_probability` get `.low` (wavy amber underline, `title` "Confidence 20%"). "Highlight unsure words" toggles `.plain` on the list.
8. On page load it polls `GET /ready` every 3 s (plain `fetch`: a 503 there is expected). While `model_loading` a `role="status"` banner says the model is loading, with `downloaded_mb` when above 0; the form stays usable because uploads queue (ADR 0009). `low_disk` shows a warning and keeps polling; `model_failed` shows the error box and stops; 200 hides the banner and stops.
9. The list gets `dir` and `lang` from `transcript.language` (or `requested_language` while processing; `dir="auto"` if neither), using `config.rtl_languages`. Styles use logical properties, so the time column sits on the start side in RTL.

10. Layout: header bar (wordmark, model chip Ready / Loading model… / Model failed / Low disk from the same `/ready` poll, theme toggle), then a two-column grid from 960px (sticky "New transcription" panel, job panel) that stacks below. `#empty` shows until a job starts; `#job` shows after. While queued, before the first segment, three skeleton lines show.
11. Theme: System / Light / Dark cycles on the header button, saved in `localStorage` key `theme` and applied as `data-theme` on `<html>` (none = follow the OS). Colours are `light-dark()` custom properties in `:root`, so there is one palette block, not two.
12. Upload: a drop on any part of the page is accepted (full-page overlay while dragging files). A chosen file shows as a chip (name, KB/MB, "Remove file"). The default screen is zero-touch: only the drop zone and Transcribe show. Language and "Context / special words" (`#language`, `#hotwords`) sit in a native `<details id="advanced">` drawer ("Advanced" / "מתקדם"), closed on every load and not remembered; tests must click `#advanced summary` before touching them. The file input has no `required`: `upload.js` validates and shows the error, which the "Dismiss" button hides.
13. Confidence timeline (`#timeline`, `role="img"`, label like "8 segments, 3 need checking"): one slice per segment, `flex-grow` = duration (set through CSSOM, so the CSP allows it), amber if the segment has flags or a low-confidence word, plus a playhead. Gaps between segments are not drawn. Clicking a slice seeks to that segment; slices are `aria-hidden` because the segment list is the keyboard path. It grows with live segments and is rebuilt on the final swap.

14. Recent (round 2): left column under "New transcription". `localStorage` key `jobs` holds up to 20 `{id, name, size, created_at}`, newest first, added when an upload is accepted and removed on Delete. On load each job's status is fetched (3 at a time) with `request()` (no global error): 404 drops the entry silently, any other failure shows "Unavailable". Clicking an item re-fetches the job and renders it with no player (`#playback-note`, playhead hidden; the server has no media endpoint). Per-browser because there are no accounts (ADR 0010); it is a marked `TRADE-OFF`. The open job refreshes its own entry on every render; other non-terminal entries refresh on reload.
15. Keyboard: Space/K play-pause, J/Left and L/Right seek 5 s (media meaning, also in RTL), `/` focuses Find, `?` opens the shortcuts `<dialog>` (also the header button). Ignored in input/select/textarea/contenteditable/audio/video, with Ctrl/Meta/Alt held, and while the dialog is open; Space on a focused button/link stays native. Focus returns to the opener on close.
16. Find in transcript (`#find`, `type=search`): case- and diacritics-insensitive (Hebrew niqqud dropped), matches single words by substring (a phrase with a space matches nothing), `.word.match` on hits, `.active` on the current one, count in an `aria-live` span, Enter / Shift+Enter step. Re-run when live segments arrive.
17. UI language: `STRINGS = {en, he}` in `strings.js`; static text uses `data-i18n`, `data-i18n-aria`, `data-i18n-title`, `data-i18n-placeholder`, dynamic text uses `t()` / `tn()` (plurals). Saved in `localStorage` key `ui-lang`; default Hebrew only if `navigator.language` starts with `he`. Sets `<html lang dir>`. The transcript list keeps its own `dir`/`lang` from the transcript language (ADR 0017). Server error messages are shown as sent. Add a string to both languages; English texts and accessible names are pinned by the tests. Below 600px header buttons are icon-only (the language switch shows EN / עב, the model chip a dot) so the header fits 390px with slack for wider fonts.

18. Record (client-only): `#record` uses `getUserMedia` + `MediaRecorder` (webm/opus, else ogg), shows `mm:ss` elapsed in `#record-time`, stops at 30 min, releases every track on stop, and hands a `recording-<timestamp>.webm|ogg` `File` to `setFile()`, the same path as a drop; the user then presses Transcribe. Denied or missing microphone shows the normal error box; the row is hidden when `MediaRecorder` is undefined. Marked `TRADE-OFF` (recording held in memory).
19. Saved terms: "Save terms" merges the `#hotwords` terms (split on commas/newlines, trimmed, deduped ignoring case, at most 40, at most the field's `maxlength` when joined) into `localStorage` key `hotwordsDictionary`. They show as chips (`textContent`): the term adds itself to the field, `×` removes it from storage. An empty field is prefilled from the dictionary on load, so saved terms are sent even while the Advanced drawer stays closed; the chips live in the drawer. Marked `TRADE-OFF` (per browser).
20. Speed: `#speed` (0.75x to 2x) sets `playbackRate` and `defaultPlaybackRate` on both players (a new source resets `playbackRate`, not the default) and is saved in `localStorage` key `playbackRate`. No keyboard shortcut: the shortcuts table is for keys that act on the transcript or the player's position.

API errors show `error.message` and `error.request_id` in one `role="alert"` box with a "Dismiss" button.

## Security rules (keep them)

- All API and user text reaches the DOM through `textContent` or element properties. `tests/integration/test_ui.py` fails if any `app/static/*.js` contains `innerHTML`, `outerHTML`, `insertAdjacentHTML`, `document.write` or `eval(`.
- Transcript text carries `dir="auto"` (Hebrew is RTL). Do not use physical `left`/`right` in `styles.css`.
- Never assign API or user text to `src` or `href` except the `links.download` anchors; the one `createObjectURL` line stays as it is (CodeQL alert #20 is a known false positive).
- Animations (new segment, progress shimmer, skeleton pulse) are off under `prefers-reduced-motion`.
- `SecurityHeadersMiddleware` (`app/api/middleware.py`) sets `X-Content-Type-Options: nosniff` and `Referrer-Policy: no-referrer` on every response, and the CSP on `/` only. `/docs` stays without CSP because Swagger UI needs inline scripts and a CDN.
- The CSP forbids inline script and style: no `<script>` body, no `style=` attribute, no `onclick=`. Put code in a module under `app/static/` and rules in `styles.css`.
- Download links use the server's `Content-Disposition`; filenames shown to the user are display-only.

## Tests

`tests/integration/test_ui.py` checks served files, headers and the forbidden sinks. `tests/browser/test_live_transcript.py` (`make browser`, CI job `browser`) runs a real server with `FakeEngine` and drives headless Chromium: segments appear while processing, clicking a word or a time button seeks the player, low-confidence words and their toggle, `dir`/`lang` for Hebrew and English, and no console errors in a full run. Set `UI_SHOTS=<dir>` to save screenshots. `tests/browser/test_ui_polish.py` covers the theme toggle and its persistence, the model chip, the file chip and Remove, error Dismiss, the confidence timeline (one slice per segment, click seeks), the empty state, Copy text (real clipboard) and no horizontal overflow at 390px. `tests/browser/test_ui_round2.py` covers Recent (add, reload, reopen, delete, expired id), shortcuts, the dialog, Find, the Hebrew UI (rtl, persistence, default from the browser language, no console errors) and the 390px header. Shared fixtures (server, browser, page, media) live in `tests/browser/conftest.py`. `tests/browser/test_model_loading.py` starts a server whose model takes 6 s to load and checks the banner shows, the form stays enabled, and the banner hides once ready.

Not covered: the banner's MB line, `model_failed` and `low_disk` texts, drag-and-drop and the full-page overlay, XHR upload progress and its percentage, video files, how dark mode looks (only the `data-theme` attribute is tested), the playhead position, the skeleton lines, a first-paint flash of the wrong theme (the script is deferred), auto-scroll behaviour, and the real Whisper output. Check those by hand with `make up`.
