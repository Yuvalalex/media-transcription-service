"""Transcribe one file with the engine alone, no server: the engine seam stands on its own.

uv run python -m scripts.transcribe_file tests/data/jfk.flac --model tiny --format srt
"""

from __future__ import annotations

import argparse
import sys
import tempfile
import time
from pathlib import Path

from app.config import Settings
from app.domain.formats import render
from app.engines import build_engine
from app.logging import configure_logging
from app.services.media import Media


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("file", type=Path)
    parser.add_argument("--model", default=None, help="MODEL_NAME override, e.g. tiny")
    parser.add_argument("--hebrew-model", default=None, help="HEBREW_MODEL_NAME; '' disables")
    parser.add_argument("--language", default=None)
    parser.add_argument("--format", default="txt", choices=["txt", "srt", "vtt", "json"])
    args = parser.parse_args()

    overrides = {"log_json": False, "log_level": "WARNING"}
    if args.model is not None:
        overrides["model_name"] = args.model
    if args.hebrew_model is not None:
        overrides["hebrew_model_name"] = args.hebrew_model
    settings = Settings(**overrides)  # type: ignore[arg-type]
    configure_logging(settings.log_level, json=False)

    media = Media()
    info = media.probe(args.file)
    engine = build_engine(settings)
    started = time.perf_counter()
    engine.load()
    loaded = time.perf_counter()
    with tempfile.TemporaryDirectory() as tmp:
        wav = Path(tmp) / "audio.wav"
        media.to_wav16k_mono(args.file, wav, info.duration)
        transcript = engine.transcribe(wav, args.language, lambda _: None, lambda: False)
    finished = time.perf_counter()

    sys.stdout.write(render(transcript, args.format))
    rtf = (finished - loaded) / info.duration
    print(
        f"\n# model={transcript.model} language={transcript.language} "
        f"({transcript.language_probability:.2f}, {transcript.routed_by}) "
        f"load={loaded - started:.1f}s rtf={rtf:.2f}",
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
