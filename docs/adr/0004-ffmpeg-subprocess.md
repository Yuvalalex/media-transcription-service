# 0004. ffmpeg and ffprobe run as subprocesses

Status: Accepted (2026-12-15)

## Context
faster-whisper can decode media itself with PyAV, so a separate ffmpeg step looks redundant.

## Decision
`services/media.py` runs `ffprobe` (30 s timeout) at intake and `ffmpeg` (timeout `0.5 × duration + 60 s`) before transcription, producing 16 kHz mono WAV. Argument lists only, never a shell.

## Consequences
- A malicious or broken file crashes or hangs ffmpeg, not the server, and is killed by the timeout.
- Intake rejects files with no audio stream (415) or that cannot be decoded (422) before a job exists.
- ffmpeg must be in the image (it is, in the final stage).
