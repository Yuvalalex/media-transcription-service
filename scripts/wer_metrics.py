"""Pure helpers for the FLEURS benchmark: text normalization, TSV sampling, bootstrap CI.

No model, disk layout or network beyond the TSV path you hand in.
Limit: the Hebrew normalizer is rule-based (no spelling variants such as ktiv male vs haser).
"""

from __future__ import annotations

import csv
import random
import re
from dataclasses import dataclass
from pathlib import Path

import jiwer
from whisper_normalizer.english import EnglishTextNormalizer

_MAQAF = "־"
_NIQQUD = re.compile("[֑-ֽֿ-ׇ]")  # cantillation + points, maqaf kept for now
_INNER_QUOTE = re.compile(r"(?<=[^\W\d_])[׳״'\"`’”](?=[^\W\d_])")  # noqa: RUF001
_PUNCT = re.compile(r"[^\w\s]|_")
_english = EnglishTextNormalizer()


def normalize_english(text: str) -> str:
    return str(_english(text))


def normalize_hebrew(text: str) -> str:
    text = _NIQQUD.sub("", text)
    text = _INNER_QUOTE.sub("", text).replace(_MAQAF, " ").replace("-", " ")
    return " ".join(_PUNCT.sub(" ", text).casefold().split())


@dataclass(frozen=True)
class Clip:
    sentence_id: str
    wav: str
    reference: str


def read_fleurs_tsv(path: Path) -> list[Clip]:
    # Columns 0-2 are id, wav, raw transcription; the tail length varies per row.
    with path.open(encoding="utf-8", newline="") as f:
        return [Clip(r[0], r[1], r[2]) for r in csv.reader(f, delimiter="\t", quotechar='"') if r]


def sample_clips(clips: list[Clip], n: int, seed: int) -> list[Clip]:
    """One clip per sentence id (FLEURS repeats sentences across speakers), seeded."""
    first: dict[str, Clip] = {}
    for clip in clips:
        first.setdefault(clip.sentence_id, clip)
    ids = sorted(first)
    return [first[i] for i in random.Random(seed).sample(ids, min(n, len(ids)))]  # noqa: S311


def bootstrap_wer_ci(
    refs: list[str], hyps: list[str], n_boot: int = 1000, seed: int = 0
) -> tuple[float, float]:
    """95% CI of corpus WER, resampling clips with replacement."""
    words = [len(r.split()) for r in refs]
    errors = [jiwer.wer(r, h) * w for r, h, w in zip(refs, hyps, words, strict=True)]
    rng = random.Random(seed)  # noqa: S311 (reproducible statistics, not security)
    rates = sorted(
        sum(errors[i] for i in idx) / sum(words[i] for i in idx)
        for idx in (rng.choices(range(len(refs)), k=len(refs)) for _ in range(n_boot))
    )
    return rates[int(0.025 * n_boot)], rates[int(0.975 * n_boot) - 1]
