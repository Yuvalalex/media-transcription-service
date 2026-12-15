"""Benchmark the engine without the server: load time, RTF and WER per model.

uv run python -m scripts.benchmark --models tiny,small          (jfk smoke check)
uv run python -m scripts.benchmark fleurs --langs he_il,en_us --n 40
uv run python -m scripts.benchmark fleurs --langs en_us --draft-model small   (ADR 0018 cascade)

Limits: jfk is one 11-second English clip, so its WER is a smoke check. FLEURS mode scores a
seeded sample (default 40 clips, one per sentence) of the FLEURS test split (CC-BY-4.0, read
from the Hugging Face cache, never copied into the repo): read WER with its bootstrap CI, not
as a leaderboard number. Hebrew and English are normalized by different rule-based
normalizers, so numbers are comparable across models, not across languages. RTF is CPU
wall-clock on the machine named in the JSON metadata, one clip at a time, warm model.
"""

from __future__ import annotations

import argparse
import datetime
import gc
import json
import os
import platform
import re
import subprocess
import tarfile
import tempfile
import time
from collections.abc import Callable
from importlib.metadata import version
from pathlib import Path
from typing import Any

import jiwer
from huggingface_hub import hf_hub_download

from app.config import Settings
from app.engines import build_engine
from app.engines.base import Engine
from app.engines.cascade import CascadeEngine
from app.engines.routing import RoutingEngine
from app.logging import configure_logging
from app.services.media import Media
from scripts.wer_metrics import (
    bootstrap_wer_ci,
    normalize_english,
    normalize_hebrew,
    read_fleurs_tsv,
    sample_clips,
)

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


# FLEURS config -> (Whisper language code, normalizer)
FLEURS = {"he_il": ("he", normalize_hebrew), "en_us": ("en", normalize_english)}


def _fetch_clips(lang: str, n: int, seed: int, dest: Path) -> list[tuple[str, Path, str]]:
    """Sample clips and extract only their wavs; returns (sentence id, wav path, reference)."""
    tsv = hf_hub_download("google/fleurs", f"data/{lang}/test.tsv", repo_type="dataset")
    tar = hf_hub_download("google/fleurs", f"data/{lang}/audio/test.tar.gz", repo_type="dataset")
    chosen = {c.wav: c for c in sample_clips(read_fleurs_tsv(Path(tsv)), n, seed)}
    out: list[tuple[str, Path, str]] = []
    with tarfile.open(tar) as tf:
        for member in tf:
            clip = chosen.get(Path(member.name).name)
            if clip is not None and member.isfile():
                tf.extract(member, dest, filter="data")
                out.append((clip.sentence_id, dest / member.name, clip.reference))
    return out


def run_fleurs(
    model: str,
    language: str,
    clips: list[tuple[str, Path, str]],
    norm: Callable[[str], str],
    seed: int,
    *,
    draft: str = "",
    threshold: float = 0.5,
) -> dict[str, Any]:
    settings = Settings(
        model_name=model,
        draft_model_name=draft,
        cascade_word_probability=threshold,
        hebrew_model_name="",
        log_json=False,
    )
    media = Media()
    engine = build_engine(settings)
    started = time.perf_counter()
    engine.load()
    load_s = time.perf_counter() - started
    rows: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory() as tmp:
        wav = Path(tmp) / "audio.wav"
        for sentence_id, src, reference in clips:
            duration = media.probe(src).duration
            media.to_wav16k_mono(src, wav, duration)
            t0 = time.perf_counter()
            hyp = engine.transcribe(wav, language, lambda _: None, lambda: False).text
            elapsed = time.perf_counter() - t0
            ref_n, hyp_n = norm(reference), norm(hyp)
            if not ref_n:
                continue
            rows.append(
                {
                    "id": sentence_id,
                    "duration_s": duration,
                    "transcribe_s": elapsed,
                    "ref": reference,
                    "hyp": hyp,
                    "ref_norm": ref_n,
                    "hyp_norm": hyp_n,
                    "wer": jiwer.wer(ref_n, hyp_n),
                }
            )
    escalated = _escalated_share(engine)
    del engine
    gc.collect()  # one model resident at a time
    refs, hyps = [r["ref_norm"] for r in rows], [r["hyp_norm"] for r in rows]
    low, high = bootstrap_wer_ci(refs, hyps, seed=seed)
    return {
        "language": language,
        "model": model,
        "draft_model": draft,
        "cascade_threshold": threshold if draft else None,
        "escalated_share": escalated,
        "clips": len(rows),
        "wer": jiwer.wer(refs, hyps),
        "wer_ci95": [low, high],
        "cer": jiwer.cer(refs, hyps),
        "rtf": sum(r["transcribe_s"] for r in rows) / sum(r["duration_s"] for r in rows),
        "load_s": load_s,
        "rows": rows,
    }


def _escalated_share(engine: Engine) -> float | None:
    """Share of the audio the refine model re-read (ADR 0018); `None` without a cascade."""
    general = engine.general if isinstance(engine, RoutingEngine) else engine
    if isinstance(general, CascadeEngine) and general.audio_seconds:
        return general.escalated_seconds / general.audio_seconds
    return None


def _cpu_brand() -> str:
    try:
        out = subprocess.run(
            ["sysctl", "-n", "machdep.cpu.brand_string"], capture_output=True, text=True, check=True
        )
        return out.stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return platform.processor() or platform.machine()  # not macOS


def fleurs_main(args: argparse.Namespace) -> int:
    models = {"he_il": args.he_models, "en_us": args.en_models}
    settings = Settings(log_json=False)
    runs: list[dict[str, Any]] = []
    # Without a draft model the threshold means nothing: one run per model.
    thresholds = [0.5]
    if args.draft_model:
        thresholds = [float(t) for t in args.cascade_threshold.split(",")]
    with tempfile.TemporaryDirectory() as tmp:
        for lang in (x.strip() for x in args.langs.split(",") if x.strip()):
            language, norm = FLEURS[lang]
            clips = _fetch_clips(lang, args.n, args.seed, Path(tmp) / lang)
            for model in (m.strip() for m in models[lang].split(",") if m.strip()):
                for t in thresholds:
                    args_ = (model, language, clips, norm, args.seed)
                    runs.append(run_fleurs(*args_, draft=args.draft_model, threshold=t))
    print("| Language | Model | Clips | WER [95% CI] | CER | RTF | Load s | Escalated |")
    print("|----------|-------|-------|--------------|-----|-----|--------|-----------|")
    for r in runs:
        lo, hi = r["wer_ci95"]
        name = r["model"]
        if r["draft_model"]:
            name = f"{r['draft_model']} -> {name} @{r['cascade_threshold']}"
        share = "-" if r["escalated_share"] is None else f"{r['escalated_share']:.0%}"
        print(
            f"| {r['language']} | {name} | {r['clips']} | {r['wer']:.1%} "
            f"[{lo:.1%}, {hi:.1%}] | {r['cer']:.1%} | {r['rtf']:.2f} | {r['load_s']:.1f} "
            f"| {share} |"
        )
    meta = {
        "cpu": _cpu_brand(),
        "cpu_count": os.cpu_count(),
        "compute_type": settings.compute_type,
        "beam_size": settings.beam_size,
        "faster_whisper": version("faster-whisper"),
        "n": args.n,
        "seed": args.seed,
        "date": datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds"),
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"meta": meta, "runs": runs}, ensure_ascii=False, indent=2) + "\n")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("mode", nargs="?", choices=["jfk", "fleurs"], default="jfk")
    parser.add_argument("--models", default="tiny,small", help="jfk: comma-separated MODEL_NAMEs")
    parser.add_argument("--langs", default="he_il,en_us", help="fleurs: he_il and/or en_us")
    parser.add_argument("--he-models", default="ivrit-ai/whisper-large-v3-turbo-ct2,large-v3-turbo")
    parser.add_argument("--en-models", default="large-v3-turbo")
    parser.add_argument(
        "--draft-model", default="", help="fleurs: DRAFT_MODEL_NAME; each model then refines it"
    )
    parser.add_argument(
        "--cascade-threshold",
        default="0.5",
        help="fleurs with --draft-model: comma list of CASCADE_WORD_PROBABILITY, one row each",
    )
    parser.add_argument("--n", type=int, default=40, help="fleurs: clips per language")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--out", default="docs/benchmarks/fleurs.json")
    args = parser.parse_args()
    configure_logging("WARNING", json=False)
    if args.mode == "fleurs":
        return fleurs_main(args)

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
