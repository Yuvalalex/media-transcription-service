"""Media files generated with ffmpeg at test time, so the repo carries no binaries but jfk.flac."""

from __future__ import annotations

import subprocess
from pathlib import Path

JFK = Path(__file__).parent / "data" / "jfk.flac"


def _ffmpeg(*args: str) -> None:
    subprocess.run(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *args],
        check=True,
        capture_output=True,
    )


def tone(path: Path, seconds: float = 2.0) -> Path:
    _ffmpeg("-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}", str(path))
    return path


def quiet_tone(path: Path, seconds: float = 2.0, volume_db: float = -40) -> Path:
    _ffmpeg(
        *("-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}"),
        *("-af", f"volume={volume_db}dB", "-c:a", "pcm_s16le", str(path)),
    )
    return path


def silence(path: Path, seconds: float = 2.0) -> Path:
    _ffmpeg("-f", "lavfi", "-i", "anullsrc=r=16000:cl=mono", "-t", str(seconds), str(path))
    return path


def long_silence(path: Path, seconds: int = 7200) -> Path:
    """Low-bitrate mono mp3 (about 7 MB for two hours): long, but cheap to upload."""
    _ffmpeg(
        *("-f", "lavfi", "-i", "anullsrc=r=16000:cl=mono", "-t", str(seconds)),
        *("-c:a", "libmp3lame", "-b:a", "8k", str(path)),
    )
    return path


def exact_silence(path: Path, seconds: int) -> Path:
    """8 kHz mono FLAC: STREAMINFO holds the sample count, so ffprobe reports exactly `seconds`."""
    _ffmpeg(
        *("-f", "lavfi", "-i", "anullsrc=r=8000:cl=mono", "-t", str(seconds)),
        *("-c:a", "flac", str(path)),
    )
    return path


def video_without_audio(path: Path, seconds: float = 1.0) -> Path:
    _ffmpeg(
        "-f",
        "lavfi",
        "-i",
        f"color=c=black:s=64x64:d={seconds}",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        str(path),
    )
    return path


def video_with_tone(path: Path, seconds: float = 1.0) -> Path:
    _ffmpeg(
        "-f",
        "lavfi",
        "-i",
        f"color=c=black:s=64x64:d={seconds}",
        "-f",
        "lavfi",
        "-i",
        f"sine=frequency=440:duration={seconds}",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-shortest",
        str(path),
    )
    return path


def not_media(path: Path) -> Path:
    path.write_text("this is not audio\n")
    return path


def repeated_jfk(path: Path, times: int, gap_seconds: float = 10.0) -> Path:
    """jfk.flac `times` times with `gap_seconds` of silence between (the ~3-minute e2e file)."""
    parts = []
    for _ in range(times):
        parts += ["-i", str(JFK)]
    filters = (
        "".join(f"[{i}:a]apad=pad_dur={gap_seconds}[a{i}];" for i in range(times))
        + "".join(f"[a{i}]" for i in range(times))
        + f"concat=n={times}:v=0:a=1[out]"
    )
    _ffmpeg(
        *parts, "-filter_complex", filters, "-map", "[out]", "-ar", "16000", "-ac", "1", str(path)
    )
    return path
