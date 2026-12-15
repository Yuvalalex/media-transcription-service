# Start here: the service explained from zero

You do not need to know speech recognition or backend engineering to read this page. Every idea starts with a plain picture, then gets its real name. Terms in **bold** are the real names you will meet in the code and the other docs. Short definitions of every piece of jargon are in the [jargon table](#5-jargon-table).

## 1. What the service does

You upload an audio or video file. The service listens to it with an open-source AI model and gives you back the words, each with a time. You can read them live while it works, then download them as TXT, SRT (subtitles), VTT (web subtitles) or JSON.

```mermaid
flowchart LR
    A["Your file<br/>meeting.mp3"] --> S["The service"]
    S --> T["Text with timestamps<br/>00:00:01 Hello and welcome<br/>00:00:04 to the meeting"]
```

It runs as one program in one container. Hebrew gets a special Hebrew-trained model, because it is far more accurate on Hebrew than the general one.

## 2. One file's journey

This is what happens from your point of view. Nothing here needs code knowledge: the browser talks to the service, the service takes a ticket, a background worker does the slow part, and the browser keeps asking "anything new?"

```mermaid
sequenceDiagram
    actor User
    participant Browser
    participant API as Service API
    participant DB as SQLite order book
    participant Worker as Background worker

    User->>Browser: Pick a file, press Upload
    Browser->>API: Send the file
    API->>API: Check size, rate, file type, queue room
    API->>DB: Write a job with status queued
    API-->>Browser: 202 Accepted, here is your job id
    Note over Browser,API: The answer comes back at once, long before the text exists
    Worker->>DB: Take the next queued job
    Worker->>Worker: Convert audio to 16 kHz mono WAV
    Worker->>Worker: Detect language, pick the model
    loop Every few seconds of speech
        Worker->>DB: Save the new segment and the progress
        Browser->>API: Anything new for my job id?
        API-->>Browser: New segments so far
        Browser-->>User: Words appear on screen
    end
    Worker->>DB: Save the full transcript, status completed
    Browser->>API: Download as SRT
    API-->>Browser: The subtitle file
```

Why not wait for the text inside the upload request? A long recording can take as long as the recording itself. A web request that long would time out and block everything else. So the service answers fast and works in the background.

## 3. The five ideas you need

### Idea 1: a speech-to-text model

Think of a person who has listened to millions of hours of speech while reading the matching written text. They learned which sounds go with which words. Now you play new audio and they write down what they hear.

That person is a **speech-to-text model**. This service uses **Whisper**, a model made by OpenAI and trained on audio paired with text. It is open source: its weights (the learned numbers, one big file) are published on **Hugging Face**, a public site for sharing models. The service downloads them once on first start.

The service does not run Whisper in its original form. It uses **faster-whisper**, a faster re-implementation, with the same results at lower cost on a normal CPU. Details: [How a file becomes a transcript](how-transcription-works.md).

### Idea 2: convert the audio first

Think of a translator who only reads one paper size. Whatever you hand over, a clerk first copies it onto that paper size. Then the translator never has to deal with odd formats.

Uploads come as MP3, MP4, M4A, WAV and more, at all sorts of quality. The model wants one thing: audio sampled **16,000 times per second** (**16 kHz**) with a single channel (**mono**), as a plain **WAV** file. So **ffmpeg**, a standard tool for media files, converts every upload to that first. Its sibling **ffprobe** looks at the file before that, to read its length and confirm it has sound at all (a video with no audio track is rejected right away).

The converted file is called **normalized audio**. The model only ever reads that, never your original upload.

### Idea 3: language detection and routing

Think of a call centre. The first person who picks up listens for a few seconds, hears the language, and passes the caller to the right specialist. Hebrew callers go to the Hebrew specialist. Everyone else goes to the generalist.

In the service, if you do not say which language the file is in, the general model listens to the first 30 seconds of speech and names the language (**language detection**). Then a **RoutingEngine** picks the model: Hebrew goes to the `ivrit-ai` model (the same Whisper model, trained further on many hours of Hebrew by the ivrit.ai project), and every other language goes to the general `large-v3-turbo` model. The transcript records whether the language was `detected` or `requested`, and which model ran.

Why bother? The project measured it on 40 Hebrew sentences from a public test set (WER is explained in section 4, lower is better):

| Language | Model | Words wrong (WER) |
|----------|-------|-------------------|
| Hebrew | ivrit-ai | 20.3% |
| Hebrew | general large-v3-turbo | 32.3% |
| English | general large-v3-turbo | 4.8% |

On Hebrew the general model gets 32.3% of words wrong and the Hebrew model 20.3%. That is a big gain at the same speed, so Hebrew is routed. The price is memory: two models are loaded, about 3 GB instead of 1.5 GB. Setting `HEBREW_MODEL_NAME=` to empty turns routing off. See [ADR 0013](../adr/0013-language-routing.md) and [benchmarks](../benchmarks.md).

### Idea 4: the queue and the background worker

Think of a restaurant. A waiter takes your order and hands you a ticket straight away. The ticket goes on the order book. One cook works through the book, one dish at a time. You can walk away and come back, and the cook never stops to chat with new customers.

- The waiter is the **API**. It takes your upload and answers **202 Accepted** at once: "got it, here is your ticket".
- The ticket is the **job id**. Whoever knows it can see the job.
- The order book is **SQLite**, a small database kept in one file. If the kitchen burns down and reopens (the service restarts), the book is still there. Jobs that were waiting are put back in line. The one that was being cooked is marked `failed` with the code `interrupted`, and you upload it again.
- The cook is a **worker**, a background task started with the service. It takes the next waiting ticket and runs it to the end.
- A small in-memory **queue** only rings a bell to wake the cook. The order book, not the bell, is the truth about who is waiting ([ADR 0003](../adr/0003-sqlite-is-the-queue-truth.md)).

Two safety limits: the book has room for 20 waiting jobs (`MAX_QUEUE_SIZE`), and past that the answer is `503 queue_full`. A job also has a deadline, three times the audio length plus five minutes, after which it fails with `timeout`.

You can cancel. A waiting job is cancelled at once. A job being cooked stops at the end of the current sentence, not instantly: a running Python thread cannot be killed from outside, so the worker checks "should I stop?" after each segment ([ADR 0007](../adr/0007-cooperative-stop.md)).

If you upload exactly the same file with the same settings again, the service reuses the earlier transcript and the job is `completed` right away ([ADR 0016](../adr/0016-content-cache.md)).

### Idea 5: job statuses

Every job has exactly one status. It only moves forward, and three statuses are final.

```mermaid
stateDiagram-v2
    [*] --> queued: upload accepted
    queued --> processing: worker picks it up
    queued --> cancelled: user cancels
    processing --> completed: transcript saved
    processing --> failed: error, timeout or restart
    processing --> cancelled: user cancels, stops at next segment
    completed --> [*]
    failed --> [*]
    cancelled --> [*]
```

`completed`, `failed` and `cancelled` are **terminal**: a job never leaves them. Every move goes through one function, `JobRepository.transition(id, from, to)`. It is a conditional database update ("change to processing only if it is still queued"), so when a cancel and a worker pick-up collide, the database picks exactly one winner.

## 4. Measuring quality and speed

Two numbers appear all over the README and benchmarks. Both are "lower is better".

### WER: how many words are wrong

**WER** (word error rate) compares the model's text to the correct text, written by a human. Count the words it got wrong (substituted, missing or invented) and divide by the number of words in the correct text.

Worked example. The correct text has 10 words. The model gets 2 of them wrong:

```text
Reference:  the cat sat on the mat and looked at me
Model:      the cat sat on a   mat and looked at     (a for the, "me" missing)
Errors:     0   0   0   0  1   0   0   0      0   1  = 2 errors
WER = 2 / 10 = 20%
```

So a WER of 20.3% means roughly 1 word in 5 is wrong. The README row "he, ivrit-ai: 20.3%" says that. English at 4.8% is about 1 word in 21. **CER** is the same idea counted in characters, which is gentler on a single wrong letter.

Read the number with care. The test is 40 short clips of read speech per language, so it ranks models well but does not predict your noisy meeting recording. The table also shows a 95% confidence range, for example `[14.5%, 26.9%]`: the true value probably sits inside it.

### RTF: how fast it runs

**RTF** (real-time factor) is processing time divided by audio length.

Worked example. A 60-second recording takes 30 seconds to transcribe:

```text
RTF = 30 s / 60 s = 0.5
```

Below 1 means faster than real time. RTF 1.0 means an hour of audio takes an hour. RTF 1.3 means a 1-hour file takes about 78 minutes (60 x 1.3). RTF 2.0 would be twice as slow as the recording. In the README, `tiny` has RTF 0.16 (about six times faster than real time) and the large model on a laptop CPU is about 1.0 to 1.4. That is why a 2-hour file can take about 2 hours on CPU, and why the service has a queue at all.

## 5. Jargon table

| Term | Plain meaning | Where it shows up here |
|------|---------------|------------------------|
| Hugging Face | A public website that hosts AI models and datasets, like GitHub for models | Models are downloaded from it on first start; `HF_HOME` cache volume; [README](../../README.md#models-and-licences) |
| Whisper | OpenAI's open speech-to-text model family | `MODEL_NAME`, [ADR 0002](../adr/0002-engine-and-model.md) |
| faster-whisper / CTranslate2 | A faster way to run Whisper on ordinary hardware (CTranslate2 is the engine underneath it) | `app/engines/faster_whisper_engine.py`; model repos ending `-ct2` |
| int8 quantization | Storing the model's numbers as small whole numbers instead of decimals: smaller and faster, tiny loss in accuracy | `COMPUTE_TYPE=int8` |
| CPU vs GPU | CPU is the general chip in every computer; GPU is the graphics chip, much faster for AI but not always present | `DEVICE=cpu` by default; `Dockerfile.gpu` for GPU |
| Beam search | When unsure, the model keeps several candidate sentences alive and picks the best; more beams, slower, usually better | `BEAM_SIZE=5` |
| VAD (voice activity detection) | A filter that finds where speech is and skips silence | `vad_filter` in the engine; also used in language detection |
| Hallucination | The model writes words nobody said, often on silence or noise, or repeats a phrase | `possible_hallucination` flag in `app/domain/quality.py` |
| Segment | One timed piece of transcript: start, end, text, per-word times | The thing shown live; `Segment` in the glossary |
| Segment flag | A review hint on a segment (`possible_hallucination`, `low_confidence`). Text is never deleted | [GLOSSARY.md](../../GLOSSARY.md), [ADR 0014](../adr/0014-decoding-profile.md) |
| Hotwords | Names and terms you give so the model spells them right | Upload field `hotwords`; shown as "names and terms" in the UI |
| API | The set of web addresses a program can call to use the service | `/api/v1/transcriptions`; [architecture](../architecture.md#api) |
| Endpoint | One address plus an action, for example `POST /transcriptions` to upload | The API table in [architecture.md](../architecture.md#api) |
| HTTP status code | A three-digit number in every reply saying how it went | See the next rows |
| 202 Accepted | "I took your request and will work on it" | Upload reply |
| 404 Not Found | That id does not exist, or it expired | `not_found` |
| 409 Conflict | The action does not fit the current state, for example downloading before it finishes | `not_ready`, `conflict` |
| 413 Too Large | The file or the audio is longer than the limit | `file_too_large`, `media_too_long` |
| 415 Unsupported Media | Wrong file type, or no audio inside | `unsupported_media` |
| 429 Too Many Requests | You are uploading too fast (10 per minute per address) | `rate_limited` |
| 503 Service Unavailable | The service cannot take it right now: queue full, or the model is not ready | `queue_full`, `model_unavailable`, `/ready` |
| Docker | A way to package a program with everything it needs so it runs the same everywhere | `Dockerfile` |
| Docker Compose | One command that starts the container with its settings and volumes | `docker-compose.yml`, `make up` |
| Volume | A folder that lives outside the container, so data survives a rebuild | `data` (jobs, uploads) and `hf-cache` (models) |
| SQLite | A database stored in a single file, no separate server | `jobs.db`, `app/storage/` |
| asyncio | Python's way of doing many waiting tasks in one program without blocking | The queue and workers in `app/services/jobs.py` |
| Thread | A second line of work inside one program; slow model code runs on one so the server stays responsive | `asyncio.to_thread` |
| FastAPI | The Python web framework that serves the API | `app/api/`, OpenAPI docs at `/docs` |
| ADR (architecture decision record) | A short note of one decision, its reasons and its trade-offs | [docs/adr/](../adr/README.md) |
| TRADE-OFF comment | A code comment marking a deliberate shortcut and what production would do instead | `grep -rn TRADE-OFF app/`; README trade-off table |
| CI (continuous integration) | Automatic checks (tests, lint, security scans) on every push to GitHub | `.github/workflows/ci.yml`; [README](../../README.md#quality-and-security-tooling-in-ci) |

## 6. Where to look in the code

The code is built in layers. Each layer may only use the ones below it, so a change stays in one place. For example, swapping the AI model touches only the engines folder.

```mermaid
flowchart TD
    API["api: the front desk<br/>Turns web requests into calls and errors into replies<br/>app/api/routes.py, schemas.py, middleware.py"]
    SVC["services: the two managers<br/>Intake checks and saves an upload; JobService runs jobs to the end<br/>app/services/intake.py, jobs.py, media.py"]
    STO["storage: the filing room<br/>All SQL and all file paths<br/>app/storage/repository.py, files.py"]
    ENG["engines: the model seam<br/>Turns audio into segments; RoutingEngine picks the model<br/>app/engines/routing.py, faster_whisper_engine.py, fake.py"]
    DOM["domain: pure rules<br/>Job statuses, segments, TXT/SRT/VTT formats, quality flags<br/>app/domain/"]
    API --> SVC
    SVC --> STO
    SVC --> ENG
    STO --> DOM
    ENG --> DOM
```

Two more names to know. `FakeEngine` is a stand-in model that returns canned text, so tests run in seconds without downloading anything. `app/main.py` wires everything together at startup. The full picture is in [architecture.md](../architecture.md).

## 7. Reading path

| If you want to know | Read |
|---------------------|------|
| How to run it, what the API looks like, what it costs in memory and disk | [README](../../README.md) |
| Why it is built this way (one process, SQLite, no Redis, no login) | The Q&A in the README, then [docs/adr/README.md](../adr/README.md) |
| How layers, request path, job lifecycle and error codes fit together | [architecture.md](../architecture.md) |
| How a file becomes text, step by step (convert, route, decode, export) | [how-transcription-works.md](how-transcription-works.md) |
| How to run, monitor and debug a live container | [operations.md](operations.md) |
| What the web page does and its security rules | [ui.md](ui.md) |
| The accuracy and speed numbers, and how they were measured | [benchmarks.md](../benchmarks.md) |
| What a project word means | [GLOSSARY.md](../../GLOSSARY.md) |
