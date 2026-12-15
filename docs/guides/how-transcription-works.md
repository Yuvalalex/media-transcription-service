# How a file becomes a transcript

A walk through the engine layer for a reader new to the code. Words in **bold** are in [GLOSSARY.md](../../GLOSSARY.md). If speech-to-text terms are new to you, read [Start here](start-here.md) first.

The whole path in one picture:

```mermaid
flowchart TD
    A["Uploaded media file"] --> B["1. Normalize: ffmpeg writes<br/>16 kHz mono WAV"]
    B --> C{"Did the user<br/>pick a language?"}
    C -->|"no"| D["2. Detect language: general model<br/>listens to the first 30 s of speech"]
    C -->|"yes"| E["2. Route by that language"]
    D --> E
    E -->|"Hebrew"| H["Hebrew model (ivrit-ai)"]
    E -->|"any other language"| G["General model (large-v3-turbo)"]
    H --> L["3. Decode one segment at a time"]
    G --> L
    L --> M["Drop empty text, add flags,<br/>report progress, check stop"]
    M -->|"more audio"| L
    M -->|"cancel or deadline"| S["Stop: TranscriptionStopped"]
    M -->|"audio finished"| X["4. Export: TXT, SRT, VTT or JSON"]
```

## 1. Normalize

In plain words: turn whatever the user uploaded (an MP3, a phone video) into one standard kind of audio, so the model only ever sees one format.

`services/media.py` runs `ffprobe` to read the duration and check there is an audio stream, then `ffmpeg` to write **normalized audio**: 16 kHz mono 16-bit WAV, the only input the engine reads. Both run as subprocesses with timeouts (ADR 0004), so a malicious file can crash ffmpeg but not the server.

## 2. Route

In plain words: pick which model listens. Hebrew has its own specialist model. Every other language uses the general model, and the general model also works out which language it is when the user did not say.

`RoutingEngine` (ADR 0013) decides which model runs:

```text
transcribe(audio, language)
  language given?          -> route by it                  routed_by = requested
  else general.detect_language(first 30 s of speech)       routed_by = detected
  "he" and a Hebrew model  -> ivrit-ai, language="he"
  anything else            -> general model, language=<code>
```

Detection reads only the first 120 seconds of the WAV (`DETECTION_SECONDS`), runs Silero VAD (a small model that finds where speech is) on it and asks Whisper for one 30-second window.

## 3. Decode

In plain words: the model reads the audio in order and produces the text in small timed pieces called segments. Each segment is checked and reported as soon as it exists, which is what lets the page show text live and lets a cancel take effect between pieces.

`FasterWhisperEngine` reads the whole WAV into float32 samples and calls faster-whisper with the quality profile from ADR 0014:

| Setting | Value | Why (plain words, then the term) |
|---------|-------|----------------------------------|
| `beam_size` | 5 | The model keeps 5 candidate sentences while decoding and picks the best. 5 is Whisper's standard accuracy setting; a higher number is slower |
| `vad_filter` | on, `min_silence_duration_ms=500` | Voice activity detection: skip stretches of silence (500 ms or longer). The model invents fewer words when it is not asked to read silence |
| `condition_on_previous_text` | off | Do not feed the previous text back in as context. One bad passage then cannot repeat itself through a long file |
| `word_timestamps` | on | Record start, end and confidence for every word. The synced player and the "unsure word" underline need them |
| `hotwords` | from the upload | Names and terms the user typed; the model leans towards them |

faster-whisper returns a lazy generator. The engine iterates it, so each **segment** is decoded only when asked for. After each one it:

1. drops it if the text is empty,
2. adds **segment flags** (`domain/quality.py`),
3. calls `on_segment(segment)` (progress = `segment.end / duration`),
4. calls `should_stop()`; true raises `TranscriptionStopped` (cancel or deadline, ADR 0007).

## 4. Export

In plain words: the same transcript can be saved in four file types. They are plain text, two subtitle formats (SRT and VTT) and JSON with every detail.

`domain/formats.py` renders a `Transcript` as TXT, SRT (comma milliseconds, cues numbered from 1), VTT (`WEBVTT` header, dot milliseconds) or JSON (OpenAI `verbose_json` shape with words). All are pure functions with unit tests.

## Try it without the server

```bash
uv run python -m scripts.transcribe_file tests/data/jfk.flac --model tiny --hebrew-model "" --format srt
```

The last line on stderr shows the model, the language and how it was chosen, the load time and the **RTF**.
