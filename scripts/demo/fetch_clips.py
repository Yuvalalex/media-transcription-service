"""Fetch the Hebrew demo clip: one fixed FLEURS he_il test utterance, extracted to demo-assets/.

uv run python -m scripts.demo.fetch_clips

FLEURS (google/fleurs) is CC-BY-4.0: credit it wherever the demo is published.
Limit: reads the whole ~390 MB audio tar once to extract one file; it is cached by huggingface_hub.
"""

from __future__ import annotations

import csv
import tarfile
from pathlib import Path

from huggingface_hub import hf_hub_download

REPO = "google/fleurs"
OUT = Path(__file__).parent.parent.parent / "demo-assets"
TARGET_SAMPLES = 176_000  # 11 s at 16 kHz, inside the 8-15 s window


def pick_clip(rows: list[list[str]]) -> tuple[str, str]:
    """Columns: id, file, raw text, normalized, phonemes, num_samples, gender."""
    window = [r for r in rows if 128_000 <= int(r[5]) <= 240_000]
    best = min(window, key=lambda r: (abs(int(r[5]) - TARGET_SAMPLES), r[1]))
    return best[1], best[2]


def main() -> None:
    tsv = hf_hub_download(REPO, "data/he_il/test.tsv", repo_type="dataset")
    audio = hf_hub_download(REPO, "data/he_il/audio/test.tar.gz", repo_type="dataset")
    with open(tsv, encoding="utf-8", newline="") as f:
        name, text = pick_clip(list(csv.reader(f, delimiter="\t", quoting=csv.QUOTE_NONE)))
    OUT.mkdir(exist_ok=True)
    dest = OUT / "fleurs_he_il.wav"
    with tarfile.open(audio) as tar:
        for member in tar:
            if Path(member.name).name == name:
                source = tar.extractfile(member)
                assert source is not None
                dest.write_bytes(source.read())
                break
        else:
            raise SystemExit(f"{name} not found in {audio}")
    print(f"clip: {name} -> {dest}\nreference: {text}\nlicense: CC-BY-4.0 (google/fleurs)")


if __name__ == "__main__":
    main()
