from __future__ import annotations

import struct
import wave
from pathlib import Path

import pytest

from app.errors import MediaUnreadable, UnsupportedMedia
from app.services.media import Media
from tests import media_fixtures as fx


@pytest.fixture
def media() -> Media:
    return Media(probe_timeout=30)


def test_probe_reads_duration_of_audio(media: Media, tmp_path: Path) -> None:
    info = media.probe(fx.tone(tmp_path / "tone.wav", seconds=2.0))

    assert info.duration == pytest.approx(2.0, abs=0.05)


def test_probe_accepts_video_with_audio(media: Media, tmp_path: Path) -> None:
    info = media.probe(fx.video_with_tone(tmp_path / "clip.mp4"))

    assert info.duration == pytest.approx(1.0, abs=0.1)


def test_probe_rejects_video_without_audio(media: Media, tmp_path: Path) -> None:
    with pytest.raises(UnsupportedMedia):
        media.probe(fx.video_without_audio(tmp_path / "silent.mp4"))


def test_probe_rejects_text_renamed_to_mp3(media: Media, tmp_path: Path) -> None:
    with pytest.raises(MediaUnreadable):
        media.probe(fx.not_media(tmp_path / "fake.mp3"))


def test_normalize_produces_16k_mono_wav(media: Media, tmp_path: Path) -> None:
    source = fx.video_with_tone(tmp_path / "clip.mp4", seconds=1.0)
    target = tmp_path / "out.wav"

    media.to_wav16k_mono(source, target, duration=1.0)

    with wave.open(str(target)) as wav:
        assert wav.getframerate() == 16000
        assert wav.getnchannels() == 1


def test_normalize_timeout_raises_unreadable(tmp_path: Path) -> None:
    slow = Media(probe_timeout=30, convert_timeout_floor=0.0, convert_timeout_factor=0.0)
    source = fx.tone(tmp_path / "tone.wav", seconds=5.0)

    with pytest.raises(MediaUnreadable):
        slow.to_wav16k_mono(source, tmp_path / "out.wav", duration=5.0)

    assert not (tmp_path / "out.wav").exists()


def _peak(path: Path) -> int:
    with wave.open(str(path)) as wav:
        samples = struct.unpack(f"<{wav.getnframes()}h", wav.readframes(wav.getnframes()))
    return int(max(abs(sample) for sample in samples))


def test_normalize_lifts_a_quiet_recording(media: Media, tmp_path: Path) -> None:
    # dynaudnorm smooths its gain over ~15 s, so a clip shorter than that is barely lifted.
    quiet = fx.quiet_tone(tmp_path / "quiet.wav", seconds=30.0, volume_db=-40)
    target = tmp_path / "out.wav"

    media.to_wav16k_mono(quiet, target, duration=30.0)

    with wave.open(str(target)) as wav:
        assert (wav.getframerate(), wav.getnchannels(), wav.getsampwidth()) == (16000, 1, 2)
    assert _peak(target) >= 9 * _peak(quiet)  # dynaudnorm's default maximum gain is 10x
