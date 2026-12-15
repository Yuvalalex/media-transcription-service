"""Benchmark the engine on tests/data/jfk.flac, no server: load time, RTF and WER per model.

uv run python -m scripts.benchmark --models tiny,small

Limit: one 11-second English clip, so WER is a smoke check and RTF is dominated by fixed costs.
A real benchmark would use a labelled set per language (FLEURS he_il for Hebrew).
"""

from __future__ import annotations

import argparse
import re
import tempfile
import time
from pathlib import Path

import jiwer

from app.config import Settings
from app.engines import build_engine
from app.logging import configure_logging
from app.services.media import Media

JFK = Path(__file__).parent.parent / "tests" / "data" / "jfk.flac"
REFERENCE = (
    "and so my fellow americans ask not what your country can do for you "
    "ask what you can do for your country"
)


def normalize(text: str) -> str:
    return " ".join(re.sub(r"[^\w\s]", "", text.lower()).split())


def run(model: str) -> dict[str, float | str]:
    settings = Settings(model_name=model, hebrew_model_name="", log_json=False)
    media = Media()
    info = media.probe(JFK)
    engine = build_engine(settings)
    started = time.perf_counter()
    engine.load()
    loaded = time.perf_counter()
    with tempfile.TemporaryDirectory() as tmp:
        wav = Path(tmp) / "audio.wav"
        media.to_wav16k_mono(JFK, wav, info.duration)
        transcript = engine.transcribe(wav, "en", lambda _: None, lambda: False)
    finished = time.perf_counter()
    return {
        "model": model,
        "load_s": loaded - started,
        "rtf": (finished - loaded) / info.duration,
        "rtf_cold": (finished - started) / info.duration,
        "wer": jiwer.wer(REFERENCE, normalize(transcript.text)),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--models", default="tiny,small", help="comma-separated MODEL_NAME values")
    args = parser.parse_args()
    configure_logging("WARNING", json=False)

    print("| Model | Load (s) | RTF (warm) | RTF (incl. load) | WER |")
    print("|-------|----------|------------|------------------|-----|")
    for model in (m.strip() for m in args.models.split(",") if m.strip()):
        r = run(model)
        print(
            f"| {r['model']} | {r['load_s']:.1f} | {r['rtf']:.2f} | {r['rtf_cold']:.2f} "
            f"| {r['wer']:.1%} |"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
