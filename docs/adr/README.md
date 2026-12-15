# Architecture Decision Records

An ADR is a short note that records one design decision: what was decided and why, so nobody has to guess later. A new ADR replaces an old one instead of editing history. The last column says what each one means in plain words.

| # | Decision | Status | In plain words |
|---|----------|--------|----------------|
| [0001](0001-single-process.md) | One process, one container, `--workers 1` | Accepted | The whole service is one program, so you start it with one command. The price: it cannot be copied to several machines as it is |
| [0002](0002-engine-and-model.md) | faster-whisper, large-v3-turbo, int8 on CPU; ivrit-ai via env | Partially superseded by 0013, 0014 | The speech model is an open one that runs on an ordinary CPU, with no GPU needed. Parts of this were later replaced by 0013 and 0014 |
| [0003](0003-sqlite-is-the-queue-truth.md) | SQLite is the source of truth for queued jobs | Accepted | A small database file remembers every job, so a restart does not lose the waiting list, and a cancel and a worker pickup cannot both win |
| [0004](0004-ffmpeg-subprocess.md) | ffmpeg and ffprobe run as subprocesses | Accepted | A broken or malicious media file can crash the converter, but not the service |
| [0005](0005-upload-limits.md) | Upload limits enforced while bytes arrive | Accepted | Too-big files are cut off while uploading, so they never fill the disk. Too-long audio is also refused |
| [0006](0006-cancel-and-delete.md) | Cancel and delete are separate endpoints | Accepted | "Stop this job" and "erase this job" are two different actions, so nobody guesses which one happened |
| [0007](0007-cooperative-stop.md) | Cancellation and deadline stop between segments | Accepted | A running job cannot be killed on the spot. It stops after the piece it is working on, usually within seconds |
| [0008](0008-plain-html-ui.md) | Plain static HTML UI | Accepted | The web page is three small files with nothing to build or install |
| [0009](0009-model-download-at-first-start.md) | Model downloads at first start into a volume | Accepted | The first start downloads the model (minutes) and keeps it. After that it starts fast and works offline |
| [0010](0010-no-auth.md) | No accounts; the job id is the key | Accepted | There is no login. Whoever has a job's long random id can read it, so run it only on a trusted network |
| [0011](0011-job-lifecycle-module.md) | JobService owns the whole job lifecycle (`ensure_capacity` is async, see its Amendment) | Accepted | One piece of code looks after a job from "waiting" to "done", so cancel, timeout and restart rules live in one place |
| [0012](0012-intake-module.md) | Intake is its own module | Accepted | One piece of code checks every upload, cheapest check first, and leaves nothing behind when it says no |
| [0013](0013-language-routing.md) | Route Hebrew to ivrit-ai, everything else to the general model | Accepted | Hebrew audio goes to a model trained for Hebrew. Other languages use the general model, which also detects the language |
| [0014](0014-decoding-profile.md) | Sequential quality decoding by default; batching is a measured flag | Accepted | Default settings favour correct text over speed. Suspicious segments are flagged for review, never deleted |
| [0015](0015-closed-plan-decisions.md) | Plan decisions closed at approval | Accepted | The list of what was built, dropped or left for later, as agreed when the plan was approved |
| [0016](0016-content-cache.md) | Content cache: an identical upload reuses a completed transcript | Accepted | Uploading the exact same file with the same options again returns the earlier transcript at once, without running the model |
| [0017](0017-live-transcript-ui.md) | Live transcript UI: live segments, word-level playback, direction from language | Accepted (polling part replaced by 0019) | The page shows text as it is produced, highlights the word being played, marks unsure words, and lays out Hebrew right to left |
| [0018](0018-draft-and-refine.md) | Draft with a small model, refine only the unsure spans with the large one | Superseded by 0020 | A small fast model writes the whole transcript; only the parts it is unsure about are sent to the large model. Replaced by per-window escalation inside the window pool |
| [0019](0019-live-segments-over-sse.md) | Live segments pushed over server-sent events (the dynaudnorm decision was withdrawn in its Amendment) | Accepted (replaces 0017 decision 2) | The page gets each new piece of text the moment it exists, instead of asking every second. Audio volume is left as recorded, because levelling it made Hebrew transcripts worse |
| [0020](0020-window-pool.md) | Window pool: parallel acoustic windows, per-window escalation and a speed breaker | Accepted | Long audio is cut at silences and several pieces are transcribed at once, first piece first, results shown in order. Unsure pieces are redone by a stronger model unless it is too slow or failing |
