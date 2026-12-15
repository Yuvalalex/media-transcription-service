# How a file becomes a transcript

A walk through the engine layer for a reader new to the code. Words in **bold** are in [GLOSSARY.md](../../GLOSSARY.md).

## 1. Normalize

`services/media.py` runs `ffprobe` to read the duration and check there is an audio stream, then `ffmpeg` to write **normalized audio**: 16 kHz mono 16-bit WAV, the only input the engine reads. Both run as subprocesses with timeouts (ADR 0004), so a malicious file can crash ffmpeg but not the server.

## 2. Route

`RoutingEngine` (ADR 0013) decides which model runs:

```text
transcribe(audio, language)
  language given?          -> route by it                  routed_by = requested
  else general.detect_language(first 30 s of speech)       routed_by = detected
  "he" and a Hebrew model  -> ivrit-ai, language="he"
  anything else            -> general model, language=<code>
```

Detection reads only the head of the WAV (`_read_wav(path, 120)`), runs Silero VAD on it and asks Whisper for one 30-second window.

## 3. Decode

`FasterWhisperEngine` reads the whole WAV into float32 samples and calls faster-whisper with the quality profile from ADR 0014:

| Setting | Value | Why |
|---------|-------|-----|
| `beam_size` | 5 | Whisper's standard accuracy setting |
| `vad_filter` | on, `min_silence_duration_ms=500` | skip silence; fewer invented words |
| `condition_on_previous_text` | off | stops one bad window from repeating through a long file |
| `word_timestamps` | on | per-word times and probabilities for the synced player and confidence |
| `hotwords` | from the upload | bias towards names and terms the user typed |

faster-whisper returns a lazy generator. The engine iterates it, so each **segment** is decoded only when asked for. After each one it:

1. drops it if the text is empty,
2. adds **segment flags** (`domain/quality.py`),
3. calls `on_segment(segment)` (progress = `segment.end / duration`),
4. calls `should_stop()`; true raises `TranscriptionStopped` (cancel or deadline, ADR 0007).

## 4. Export

`domain/formats.py` renders a `Transcript` as TXT, SRT (comma milliseconds, cues numbered from 1), VTT (`WEBVTT` header, dot milliseconds) or JSON (OpenAI `verbose_json` shape with words). All are pure functions with unit tests.

## Try it without the server

```bash
uv run python -m scripts.transcribe_file tests/data/jfk.flac --model tiny --hebrew-model "" --format srt
```

The last line on stderr shows the model, the language and how it was chosen, the load time and the **RTF**.
