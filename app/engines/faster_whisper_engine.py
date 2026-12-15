"""faster-whisper (CTranslate2) adapter of the Engine contract (ADR 0002, 0014)."""

from __future__ import annotations

import time
import wave
from pathlib import Path
from typing import Any

import numpy as np
from faster_whisper import BatchedInferencePipeline, WhisperModel

from app.domain.context import extract_terms
from app.domain.models import Segment, Transcript, Word
from app.domain.quality import flag_segment
from app.engines.base import OnSegment, ShouldStop, TranscriptionStopped
from app.logging import get_logger

log = get_logger("app.engines.faster_whisper")

DETECTION_SECONDS = 120  # read this much audio; VAD keeps the speech, Whisper looks at 30 s of it
SAMPLE_RATE = 16000
AUTO_CONTEXT_SECONDS = 60  # head of the audio the AUTO_CONTEXT draft listens to (ADR 0020)
# faster-whisper keeps at most max_length // 2 - 1 = 223 prompt tokens of hotwords and cuts the
# rest silently; Latin terms cost at most ~1 token per 2 chars, so 300 chars always fit.
AUTO_CONTEXT_MAX_CHARS = 300
CHUNK_FRAMES = 1_000_000  # WAV read size: bounds the int16 temporaries to 2 MB


class FasterWhisperEngine:
    def __init__(
        self,
        model_name: str,
        *,
        device: str = "cpu",
        compute_type: str = "int8",
        cpu_threads: int = 0,
        num_workers: int = 1,
        beam_size: int = 5,
        batch_size: int = 0,
        auto_context: bool = False,
    ) -> None:
        self.auto_context = auto_context
        self.model_name = model_name
        self.device = device
        self.compute_type = compute_type
        self.cpu_threads = cpu_threads
        self.num_workers = num_workers
        self.beam_size = beam_size
        self.batch_size = batch_size
        self._model: Any = None
        self._pipeline: Any = None

    @property
    def model_names(self) -> list[str]:
        return [self.model_name]

    def load(self) -> None:
        log.info(
            "model.loading",
            model=self.model_name,
            device=self.device,
            compute_type=self.compute_type,
        )
        # num_workers lets WORKER_CONCURRENCY transcriptions run in parallel on one model.
        self._model = WhisperModel(
            self.model_name,
            device=self.device,
            compute_type=self.compute_type,
            cpu_threads=self.cpu_threads,
            num_workers=self.num_workers,
        )
        self._pipeline = BatchedInferencePipeline(self._model) if self.batch_size else self._model
        log.info("model.loaded", model=self.model_name)

    def detect_language(self, audio: Path) -> tuple[str, float]:
        samples = _read_wav(audio, DETECTION_SECONDS)
        if samples.size == 0:
            return "en", 0.0
        language, probability, _ = self._model.detect_language(audio=samples, vad_filter=True)
        return str(language), float(probability)

    def transcribe(
        self,
        audio: Path,
        language: str | None,
        on_segment: OnSegment,
        should_stop: ShouldStop,
        *,
        hotwords: str | None = None,
    ) -> Transcript:
        # We pass samples, not a path: faster-whisper's own decoder (PyAV) is bypassed because
        # ffmpeg already produced normalized audio, and PyAV >= 17 breaks faster-whisper 1.2.1.
        samples = _read_wav(audio)
        if self.auto_context and not hotwords:  # the user's own hotwords always win
            hotwords = self._auto_context(samples, language)
            if should_stop():
                raise TranscriptionStopped
        options: dict[str, Any] = {
            "language": language,
            "beam_size": self.beam_size,
            "vad_filter": True,
            "vad_parameters": {"min_silence_duration_ms": 500},
            "condition_on_previous_text": False,
            "word_timestamps": True,
            "hotwords": hotwords or None,
        }
        if self.batch_size:
            options["batch_size"] = self.batch_size
        raw_segments, info = self._pipeline.transcribe(samples, **options)

        segments: list[Segment] = []
        for raw in raw_segments:  # lazy generator: decoding happens as we iterate
            text = raw.text.strip()
            if text:
                segment = flag_segment(_to_segment(len(segments), raw))
                segments.append(segment)
                on_segment(segment)
            # TRADE-OFF: a thread cannot be killed, so stop waits for the current segment;
            # production would run the model in a killable subprocess (upgrade when segments
            # take tens of seconds).
            if should_stop():
                raise TranscriptionStopped
        return Transcript(
            language=info.language,
            language_probability=float(info.language_probability),
            duration=float(info.duration),
            model=self.model_name,
            routed_by="requested" if language else "detected",
            segments=segments,
        )

    def _auto_context(self, samples: Any, language: str | None) -> str | None:
        """Hotwords from a quick beam-1 draft of the first AUTO_CONTEXT_SECONDS (ADR 0020)."""
        # TRADE-OFF: the first 60 s are decoded twice; production would reuse the draft or run a
        # dedicated keyword model (upgrade when the measured added time matters).
        started = time.perf_counter()
        raw_segments, _ = self._model.transcribe(
            samples[: AUTO_CONTEXT_SECONDS * SAMPLE_RATE],
            language=language,
            beam_size=1,
            vad_filter=True,
            condition_on_previous_text=False,
            word_timestamps=False,
            hotwords=None,
        )
        terms = extract_terms(" ".join(raw.text.strip() for raw in raw_segments))
        while terms and len(", ".join(terms)) > AUTO_CONTEXT_MAX_CHARS:
            terms.pop()
        log.info(
            "engine.auto_context",
            model=self.model_name,
            terms_count=len(terms),
            terms=terms,
            draft_sec=round(time.perf_counter() - started, 2),
        )
        return ", ".join(terms) or None


def _to_segment(index: int, raw: Any) -> Segment:
    return Segment(
        id=index,
        start=round(float(raw.start), 3),
        end=round(float(raw.end), 3),
        text=raw.text.strip(),
        avg_logprob=float(raw.avg_logprob),
        no_speech_prob=float(raw.no_speech_prob),
        compression_ratio=float(raw.compression_ratio),
        words=[
            Word(
                word=w.word,
                start=round(float(w.start), 3),
                end=round(float(w.end), 3),
                probability=round(float(w.probability), 4),
            )
            for w in (raw.words or [])
        ],
    )


# TRADE-OFF: the whole file is held in memory as float32 (~460 MB per 2 h job, per running
# worker); production would stream chunks to the model (upgrade when files exceed 2 h or
# several workers share a small host).
def _read_wav(path: Path, seconds: int | None = None) -> np.ndarray[Any, np.dtype[np.float32]]:
    """Normalized audio (16 kHz mono 16-bit WAV) as float32 samples; optionally only the head."""
    with wave.open(str(path)) as wav:
        count = wav.getnframes()
        if seconds is not None:
            count = min(count, seconds * wav.getframerate())
        out = np.empty(count, dtype=np.float32)  # one output array; chunks keep the rest small
        done = 0
        while done < count:
            chunk = np.frombuffer(wav.readframes(min(CHUNK_FRAMES, count - done)), dtype=np.int16)
            if chunk.size == 0:
                break
            out[done : done + chunk.size] = chunk
            done += chunk.size
    out = out[:done]
    out /= 32768.0
    return out
