"""`_read_wav` hands faster-whisper float32 samples without holding several copies of them."""

from __future__ import annotations

import wave
from pathlib import Path

import numpy as np
import pytest

from app.engines import faster_whisper_engine as engine_module
from app.engines.faster_whisper_engine import SAMPLE_RATE, _read_wav


@pytest.fixture
def wav(tmp_path: Path) -> tuple[Path, np.ndarray]:
    """3 s of known int16 samples that include both extremes."""
    samples = (np.arange(3 * SAMPLE_RATE) * 7919 % 65536 - 32768).astype(np.int16)
    samples[0], samples[-1] = -32768, 32767
    path = tmp_path / "audio.wav"
    with wave.open(str(path), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(SAMPLE_RATE)
        out.writeframes(samples.tobytes())
    return path, samples


def test_samples_are_float32_scaled_by_32768(wav) -> None:  # type: ignore[no-untyped-def]
    path, samples = wav
    result = _read_wav(path)
    assert result.dtype == np.float32
    assert result.shape == samples.shape
    assert np.array_equal(result, samples.astype(np.float32) / 32768.0)
    assert result[0] == -1.0


def test_reading_crosses_chunk_boundaries_without_changing_values(wav, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    path, samples = wav
    monkeypatch.setattr(engine_module, "CHUNK_FRAMES", 10_007)  # not a divisor of the length
    assert np.array_equal(_read_wav(path), samples.astype(np.float32) / 32768.0)


def test_seconds_reads_only_the_head(wav, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    path, samples = wav
    monkeypatch.setattr(engine_module, "CHUNK_FRAMES", 10_007)
    result = _read_wav(path, 2)
    assert result.shape == (2 * SAMPLE_RATE,)
    assert np.array_equal(result, samples[: 2 * SAMPLE_RATE].astype(np.float32) / 32768.0)


def test_a_file_shorter_than_seconds_returns_only_what_exists(wav) -> None:  # type: ignore[no-untyped-def]
    path, samples = wav
    assert _read_wav(path, 120).shape == samples.shape
