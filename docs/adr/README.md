# Architecture Decision Records

| # | Decision | Status |
|---|----------|--------|
| [0001](0001-single-process.md) | One process, one container, `--workers 1` | Accepted |
| [0002](0002-engine-and-model.md) | faster-whisper, large-v3-turbo, int8 on CPU; ivrit-ai via env | Partially superseded by 0013, 0014 |
| [0003](0003-sqlite-is-the-queue-truth.md) | SQLite is the source of truth for queued jobs | Accepted |
| [0004](0004-ffmpeg-subprocess.md) | ffmpeg and ffprobe run as subprocesses | Accepted |
| [0005](0005-upload-limits.md) | Upload limits enforced while bytes arrive | Accepted |
| [0006](0006-cancel-and-delete.md) | Cancel and delete are separate endpoints | Accepted |
| [0007](0007-cooperative-stop.md) | Cancellation and deadline stop between segments | Accepted |
| [0008](0008-plain-html-ui.md) | Plain static HTML UI | Accepted |
| [0009](0009-model-download-at-first-start.md) | Model downloads at first start into a volume | Accepted |
| [0010](0010-no-auth.md) | No accounts; the job id is the key | Accepted |
| [0011](0011-job-lifecycle-module.md) | JobService owns the whole job lifecycle (`ensure_capacity` is async, see its Amendment) | Accepted |
| [0012](0012-intake-module.md) | Intake is its own module | Accepted |
| [0013](0013-language-routing.md) | Route Hebrew to ivrit-ai, everything else to the general model | Accepted |
| [0014](0014-decoding-profile.md) | Sequential quality decoding by default; batching is a measured flag | Accepted |
| [0015](0015-closed-plan-decisions.md) | Plan decisions closed at approval | Accepted |
| [0016](0016-content-cache.md) | Content cache: an identical upload reuses a completed transcript | Accepted |
| [0017](0017-live-transcript-ui.md) | Live transcript UI: live segments, word-level playback, direction from language | Accepted |
| [0018](0018-draft-and-refine.md) | Draft with a small model, refine only the unsure spans with the large one | Proposed |
