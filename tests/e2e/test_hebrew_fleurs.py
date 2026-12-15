"""Real language routing on real Hebrew speech: detected as `he`, transcribed by the ivrit-ai model.

The clip is one FLEURS he_il test sentence (google/fleurs, CC-BY-4.0, "FLEURS, Conneau et al.,
Google"). It is fetched at test time into the Hugging Face cache and never committed (the only
binary in the repo is tests/data/jfk.flac). The test also downloads the ivrit-ai model (~1.6 GB)
once. Limits: one 6.5 s clip on CPU int8, so the error bounds are loose; they catch a wrong route
or a broken Hebrew model, not a small accuracy drift (that is `make benchmark-wer`).
"""

from __future__ import annotations

import tarfile
from pathlib import Path

import jiwer
import pytest
from huggingface_hub import hf_hub_download

from app.config import Settings
from app.engines import build_engine
from app.engines.base import Engine
from app.services.media import Media
from scripts.wer_metrics import normalize_hebrew, read_fleurs_tsv

pytestmark = pytest.mark.e2e

FLEURS_REVISION = "70bb2e84b976b7e960aa89f1c648e09c59f894dd"
# he_il test, sentence id 1909; WER 0 with ivrit-ai in docs/benchmarks/fleurs.json
CLIP = "18204404774006265751.wav"
HEBREW_MODEL = "ivrit-ai/whisper-large-v3-turbo-ct2"


@pytest.fixture(scope="module")
def clip(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, str]:
    def fetch(filename: str) -> Path:
        return Path(
            hf_hub_download(
                "google/fleurs", filename, repo_type="dataset", revision=FLEURS_REVISION
            )
        )

    reference = next(
        (c.reference for c in read_fleurs_tsv(fetch("data/he_il/test.tsv")) if c.wav == CLIP), None
    )
    assert reference, f"{CLIP} is not in the FLEURS he_il test.tsv at {FLEURS_REVISION}"

    dest = tmp_path_factory.mktemp("fleurs")
    with tarfile.open(fetch("data/he_il/audio/test.tar.gz")) as tf:
        member = next((m for m in tf if Path(m.name).name == CLIP), None)
        assert member, f"{CLIP} is not in data/he_il/audio/test.tar.gz at {FLEURS_REVISION}"
        tf.extract(member, dest, filter="data")
    return dest / member.name, reference


@pytest.fixture(scope="module")
def engine() -> Engine:
    # The general model only detects the language here. tiny gave this clip `he` at p=0.54 on M1
    # and `ro` on CI runners; small gives `he` at p=0.99 for a ~0.5 GB download.
    routing = build_engine(Settings(model_name="small", log_json=False))
    routing.load()
    return routing


def test_hebrew_speech_is_detected_and_routed_to_the_hebrew_model(
    engine: Engine, clip: tuple[Path, str], tmp_path: Path
) -> None:
    source, reference = clip
    media = Media()
    wav = tmp_path / "audio.wav"
    media.to_wav16k_mono(source, wav, media.probe(source).duration)

    transcript = engine.transcribe(wav, None, lambda _: None, lambda: False)

    assert transcript.language == "he"
    assert transcript.routed_by == "detected"
    assert transcript.model == HEBREW_MODEL
    assert all(segment.words for segment in transcript.segments)
    ref, hyp = normalize_hebrew(reference), normalize_hebrew(transcript.text)
    assert jiwer.cer(ref, hyp) <= 0.15, f"hypothesis: {hyp!r} reference: {ref!r}"
    assert jiwer.wer(ref, hyp) <= 0.35, f"hypothesis: {hyp!r} reference: {ref!r}"
