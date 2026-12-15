# Media Transcription Service

Upload an audio or video file, get a timestamped transcript (TXT, SRT, VTT).
FastAPI + [faster-whisper](https://github.com/SYSTRAN/faster-whisper) running an open-source Whisper model from Hugging Face on CPU.

> Work in progress: built in stages, one pull request each. The full README (quick start, design decisions, benchmark, trade-offs) lands in the final stage.

## Quick start

```bash
docker compose up --build
curl http://localhost:8000/health
```

## Development

```bash
uv sync
make lint test
```
