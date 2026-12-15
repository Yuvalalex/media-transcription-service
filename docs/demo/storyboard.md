# README demo: storyboard

Target length about 60 s, 1280x720, no audio. Produced by `make demo` (see Reproduce). Times are
targets: the real recording is as long as the transcriptions take on the recording machine.

## Shot list

| Time | Shot | On screen |
|------|------|-----------|
| 0-3 s | Title card | "Media Transcription", one-line pitch |
| 3-5 s | The page | Empty upload form at http://localhost:8000 |
| 5-8 s | Hebrew upload | Cursor picks `fleurs_he_il.wav`; Language set to Hebrew |
| 8-12 s | Submit | Click Transcribe; upload progress, status "Queued" then "Transcribing: N%" |
| 12-22 s | Live text | Hebrew partial text appears, right to left |
| 22-25 s | Done | Status "Done", result with segments and download links |
| 25-30 s | English upload | `jfk.flac`, Language English, Transcribe |
| 30-42 s | Live text | English partial text grows, then "Done" |
| 42-50 s | Result | Segments with timestamps, meta line (model, RTF) |
| 50-56 s | Download SRT | Cursor clicks SRT; overlay shows the first lines of the file |
| 56-60 s | End card | Model, licences and attribution below |

## Clips and licences

| Clip | Source | Licence |
|------|--------|---------|
| Hebrew | One utterance from FLEURS `he_il` test split (`google/fleurs`), picked by `scripts/demo/fetch_clips.py` (closest to 11 s) | CC-BY-4.0: attribution required, shown on the end card and in the README |
| English | `tests/data/jfk.flac`, already in the repo | Public domain (US government work) |

Neither clip is committed beyond `jfk.flac`; the FLEURS clip lands in the gitignored `demo-assets/`.

## Reproduce

Needs the service running at http://localhost:8000 (`make up`), the Hugging Face cache for FLEURS
(or network), Google Chrome and ffmpeg.

```
make demo      # fetch_clips + record + encode
```

Steps on their own: `uv run python -m scripts.demo.fetch_clips`,
`uv run python -m scripts.demo.record`, `scripts/demo/encode.sh`.
Outputs: `docs/demo/demo.mp4` and `docs/demo/demo.gif` (the committed take: 48 s, GIF 638 KB, MP4 323 KB).

Live text only shows for an uncached job. Within the result TTL (24 h) a second recording of the
same clip is served from the content cache (ADR 0016) and finishes instantly with no live text.
Delete the earlier job for each clip in the UI (or wait out the TTL) before re-recording. The
server runs one job at a time, so other uploads in the queue stretch the video.

## Keeping it in sync with the UI

All selectors and the wait conditions are the block at the top of `scripts/demo/record.py`.
Live and final text are the `#segments li` rows; clicking one seeks the synced player.
Frames come from Chrome's CDP screencast, not Playwright video, so no Playwright browser or
ffmpeg build is downloaded.
