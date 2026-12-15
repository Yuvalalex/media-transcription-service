# Web UI

Three static files in `app/static/` (ADR 0008): `index.html`, `app.js`, `styles.css`. FastAPI serves the page at `/` and the files under `/static/*`. No build step, no framework, no CDN.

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
3. Shows the player (the local file) and the segment list as soon as the upload is accepted. Polls `GET /api/v1/transcriptions/{id}?segments_from=N` every 1 s while processing (2 s while queued), with N = segments already rendered, and appends only the new ones (ADR 0017). It follows the newest segment only if the reader is already near the bottom.
4. On `completed`: the final segments replace the live ones in one swap; download links from `links.download`; a meta line with language / model / RTF / `cached_from` / unsure-word count.
5. Playback uses `URL.createObjectURL` of the file the user picked. The server has no media endpoint, so a page reload loses the player and the job view.
6. Each word is a `<span>` with `data-start`/`data-end`. A `requestAnimationFrame` loop while playing, plus `timeupdate`/`seeked`/`pause`, marks the current segment (`.current`, `aria-current`) and word (`.word.current`); the segment is found by binary search. Clicking a word seeks to it; clicking the time button or the rest of a segment seeks to the segment start. "Follow playback" keeps the current segment in view.
7. Words with probability below `config.low_confidence_word_probability` get `.low` (wavy amber underline, `title` "Confidence 20%"). "Highlight unsure words" toggles `.plain` on the list.
8. On page load it polls `GET /ready` every 3 s (plain `fetch`: a 503 there is expected). While `model_loading` a `role="status"` banner says the model is loading, with `downloaded_mb` when above 0; the form stays usable because uploads queue (ADR 0009). `low_disk` shows a warning and keeps polling; `model_failed` shows the error box and stops; 200 hides the banner and stops.
9. The list gets `dir` and `lang` from `transcript.language` (or `requested_language` while processing; `dir="auto"` if neither), using `config.rtl_languages`. Styles use logical properties, so the time column sits on the start side in RTL.

API errors show `error.message` and `error.request_id` in one `role="alert"` box.

## Security rules (keep them)

- All API and user text reaches the DOM through `textContent` or element properties. `tests/integration/test_ui.py` fails if `app.js` contains `innerHTML`, `outerHTML`, `insertAdjacentHTML`, `document.write` or `eval(`.
- Transcript text carries `dir="auto"` (Hebrew is RTL). Do not use physical `left`/`right` in `styles.css`.
- Never assign API or user text to `src` or `href` except the `links.download` anchors; the one `createObjectURL` line stays as it is (CodeQL alert #20 is a known false positive).
- Animations (new segment, progress shimmer) are off under `prefers-reduced-motion`.
- `SecurityHeadersMiddleware` (`app/api/middleware.py`) sets `X-Content-Type-Options: nosniff` and `Referrer-Policy: no-referrer` on every response, and the CSP on `/` only. `/docs` stays without CSP because Swagger UI needs inline scripts and a CDN.
- The CSP forbids inline script and style: no `<script>` body, no `style=` attribute, no `onclick=`. Put code in `app.js` and rules in `styles.css`.
- Download links use the server's `Content-Disposition`; filenames shown to the user are display-only.

## Tests

`tests/integration/test_ui.py` checks served files, headers and the forbidden sinks. `tests/browser/test_live_transcript.py` (`make browser`, CI job `browser`) runs a real server with `FakeEngine` and drives headless Chromium: segments appear while processing, clicking a word or a time button seeks the player, low-confidence words and their toggle, `dir`/`lang` for Hebrew and English, and no console errors in a full run. Set `UI_SHOTS=<dir>` to save screenshots. `tests/browser/test_model_loading.py` starts a server whose model takes 6 s to load and checks the banner shows, the form stays enabled, and the banner hides once ready.

Not covered: the banner's MB line, `model_failed` and `low_disk` texts, drag-and-drop, XHR upload progress, video files, dark mode, auto-scroll behaviour, and the real Whisper output. Check those by hand with `make up`.
