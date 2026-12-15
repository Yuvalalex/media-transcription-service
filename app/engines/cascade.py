"""Draft-and-refine cascade (ADR 0018): a small model drafts, the large one re-reads unsure runs.

Job: wrap a draft engine and a refine engine as one `Engine`. Limits: refinement runs serially
inside the draft callback, so a job's speed is draft time plus refine time; a confidently wrong
draft is never escalated; the sums in `escalated_seconds` / `audio_seconds` are for the benchmark.
"""

from __future__ import annotations

import wave
from pathlib import Path

from app.domain.models import Segment, Transcript, Word
from app.domain.quality import flag_segment
from app.engines.base import DetectingEngine, Engine, OnSegment, ShouldStop, TranscriptionStopped
from app.logging import get_logger

log = get_logger("app.engines.cascade")

CONTEXT_SECONDS = 1.0  # audio the refine model gets on each side of a run
PROMPT_CHARS = 200  # emitted text carried into the refine model as `prompt`


class CascadeEngine:
    def __init__(
        self, draft: Engine, refine: DetectingEngine, *, word_probability: float = 0.5
    ) -> None:
        self.draft: Engine | None = draft
        self.refine = refine
        self.word_probability = word_probability
        # TRADE-OFF: cumulative and unsynchronised, read only by the benchmark; production
        # would export a metric (upgrade when the share must be watched per job).
        self.escalated_seconds = 0.0
        self.audio_seconds = 0.0

    @property
    def model_names(self) -> list[str]:
        # Refine first: callers that show one model (`/config`, the transcript) show the big one.
        return self.refine.model_names + (self.draft.model_names if self.draft else [])

    def load(self) -> None:
        self.refine.load()  # a failure here is model_unavailable: let it propagate
        if self.draft is None:
            return
        try:
            self.draft.load()
        except Exception:
            log.exception("model.load_failed", model=self.draft.model_names, fallback="refine")
            self.draft = None

    def detect_language(self, audio: Path) -> tuple[str, float]:
        # The language picks the route, so it comes from the stronger model.
        return self.refine.detect_language(audio)

    def transcribe(
        self,
        audio: Path,
        language: str | None,
        on_segment: OnSegment,
        should_stop: ShouldStop,
        *,
        hotwords: str | None = None,
        prompt: str | None = None,
    ) -> Transcript:
        if self.draft is None:
            return self.refine.transcribe(
                audio, language, on_segment, should_stop, hotwords=hotwords, prompt=prompt
            )
        pass_ = _Pass(
            self, audio, language, on_segment, should_stop, hotwords=hotwords, prompt=prompt
        )
        draft = self.draft.transcribe(
            audio, language, pass_.on_draft_segment, should_stop, hotwords=hotwords, prompt=prompt
        )
        pass_.finish()
        return draft.model_copy(
            update={"model": self.refine.model_names[0], "segments": pass_.emitted}
        )


class _Pass:
    """State of one `transcribe` call: the buffered unsure run and what was emitted so far."""

    def __init__(
        self,
        engine: CascadeEngine,
        audio: Path,
        language: str | None,
        on_segment: OnSegment,
        should_stop: ShouldStop,
        *,
        hotwords: str | None,
        prompt: str | None,
    ) -> None:
        self.engine = engine
        self.audio = audio
        self.language = language
        self.on_segment = on_segment
        self.should_stop = should_stop
        self.hotwords = hotwords
        self.prompt = prompt
        self.duration = _wav_seconds(audio)
        self.emitted: list[Segment] = []
        self.run: list[Segment] = []
        self.slices = 0
        self.escalated = 0.0

    def on_draft_segment(self, draft: Segment) -> None:
        segment = flag_segment(draft)
        weakest = min((w.probability for w in segment.words), default=1.0)
        if segment.flags or weakest < self.engine.word_probability:
            self.run.append(segment)
            return
        self._flush(next_start=segment.start)
        self._emit(segment)

    def finish(self) -> None:
        self._flush(next_start=None)
        self.engine.escalated_seconds += self.escalated
        self.engine.audio_seconds += self.duration
        log.info(
            "cascade.summary",
            escalated_seconds=round(self.escalated, 1),
            audio_seconds=round(self.duration, 1),
            escalated_share=round(self.escalated / self.duration, 3) if self.duration else 0.0,
        )

    def _flush(self, next_start: float | None) -> None:
        if not self.run:
            return
        run, self.run = self.run, []
        limit = self.duration if next_start is None else min(next_start, self.duration)
        for segment in self._refine(run, limit):
            self._emit(segment)

    def _emit(self, segment: Segment) -> None:
        numbered = segment.model_copy(update={"id": len(self.emitted)})  # ids stay contiguous
        self.emitted.append(numbered)
        self.on_segment(numbered)

    def _refine(self, run: list[Segment], limit: float) -> list[Segment]:
        start, end = run[0].start, run[-1].end
        previous_end = self.emitted[-1].end if self.emitted else 0.0
        window_start = max(previous_end, start - CONTEXT_SECONDS)
        window_end = min(limit, end + CONTEXT_SECONDS)
        if window_end <= window_start:
            return run
        if self.should_stop():
            raise TranscriptionStopped
        refine = self.engine.refine
        # TRADE-OFF: runs are refined one at a time inside the draft callback, so the draft
        # pauses meanwhile; production would batch runs or refine on a separate worker
        # (upgrade when escalated share is high and jobs are long).
        slice_path = self.audio.with_name(f"{self.audio.stem}.refine-{self.slices}.wav")
        self.slices += 1
        try:
            _write_slice(self.audio, slice_path, window_start, window_end)
            refined = refine.transcribe(
                slice_path,
                self.language,
                _ignore,
                self.should_stop,
                hotwords=self.hotwords,
                prompt=self._context() or self.prompt,
            ).segments
        finally:
            slice_path.unlink(missing_ok=True)
        self.escalated += window_end - window_start
        # A refined segment belongs to the run by its midpoint; the rest is the neighbours' text.
        kept = [s for s in (_shift(s, window_start) for s in refined) if start <= _middle(s) <= end]
        draft_probability, refined_probability = _mean_probability(run), _mean_probability(kept)
        accepted = bool(kept) and refined_probability >= draft_probability
        log.info(
            "cascade.refined",
            start=round(start, 2),
            end=round(end, 2),
            accepted=accepted,
            draft_prob=round(draft_probability, 3),
            refined_prob=round(refined_probability, 3),
        )
        if not accepted:
            return run
        model = refine.model_names[0]
        return [flag_segment(s.model_copy(update={"refined_by": model})) for s in kept]

    def _context(self) -> str | None:
        text = " ".join(s.text.strip() for s in self.emitted)
        return text[-PROMPT_CHARS:] or None


def _ignore(_: Segment) -> None:
    return None  # the refined segments come back in the transcript


def _middle(segment: Segment) -> float:
    return (segment.start + segment.end) / 2


def _mean_probability(segments: list[Segment]) -> float:
    words = [w.probability for s in segments for w in s.words]
    return sum(words) / len(words) if words else 0.0


def _shift(segment: Segment, offset: float) -> Segment:
    return segment.model_copy(
        update={
            "start": round(segment.start + offset, 3),
            "end": round(segment.end + offset, 3),
            "words": [
                Word(
                    word=w.word,
                    start=round(w.start + offset, 3),
                    end=round(w.end + offset, 3),
                    probability=w.probability,
                )
                for w in segment.words
            ],
        }
    )


def _wav_seconds(path: Path) -> float:
    with wave.open(str(path)) as wav:
        return float(wav.getnframes() / wav.getframerate())


def _write_slice(source: Path, target: Path, start: float, end: float) -> None:
    """Copy [start, end] seconds of a WAV into `target`."""
    with wave.open(str(source)) as reader, wave.open(str(target), "wb") as writer:
        rate = reader.getframerate()
        writer.setparams(reader.getparams())
        reader.setpos(int(start * rate))
        writer.writeframes(reader.readframes(int((end - start) * rate)))
