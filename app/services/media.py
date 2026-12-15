"""ffprobe / ffmpeg as subprocesses (ADR 0004): argument lists, never a shell, always a timeout."""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path

from app.errors import MediaUnreadable, UnsupportedMedia
from app.logging import get_logger

log = get_logger("app.media")

# Part of the content cache key: bump it whenever `to_wav16k_mono` changes what the engine hears.
AUDIO_PIPELINE = "16k-mono-dynaudnorm-v1"


@dataclass(frozen=True, slots=True)
class MediaInfo:
    duration: float


class Media:
    def __init__(
        self,
        probe_timeout: float = 30.0,
        convert_timeout_factor: float = 0.5,
        convert_timeout_floor: float = 60.0,
    ) -> None:
        self.probe_timeout = probe_timeout
        self.convert_timeout_factor = convert_timeout_factor
        self.convert_timeout_floor = convert_timeout_floor

    def probe(self, path: Path) -> MediaInfo:
        """Duration of the media file; raises if it has no audio stream or cannot be decoded."""
        try:
            result = subprocess.run(  # noqa: S603 - fixed argv, path is server-generated
                [
                    "ffprobe",
                    "-v",
                    "error",
                    "-print_format",
                    "json",
                    "-show_entries",
                    "format=duration:stream=codec_type,duration",
                    str(path),
                ],
                capture_output=True,
                timeout=self.probe_timeout,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise MediaUnreadable("Reading the file took too long.") from exc
        if result.returncode != 0:
            log.info("media.probe_failed", stderr=result.stderr.decode(errors="replace")[-300:])
            raise MediaUnreadable()

        data = json.loads(result.stdout or b"{}")
        audio = [s for s in data.get("streams", []) if s.get("codec_type") == "audio"]
        if not audio:
            raise UnsupportedMedia("The file has no audio track.")
        duration = _first_float(
            data.get("format", {}).get("duration"), *(s.get("duration") for s in audio)
        )
        if duration is None or duration <= 0:
            raise MediaUnreadable("Could not read the length of the audio.")
        return MediaInfo(duration=duration)

    def to_wav16k_mono(self, source: Path, target: Path, duration: float) -> None:
        """Normalized audio: 16 kHz mono PCM WAV, levelled. Deletes a partial target on failure."""
        timeout = duration * self.convert_timeout_factor + self.convert_timeout_floor
        # dynaudnorm, not loudnorm: on a 12-min file loudnorm took 19-35 s, dynaudnorm 2.8 s.
        # TRADE-OFF: the effect on accuracy is not measured with WER yet; production would A/B it
        # on the benchmark set (upgrade when the benchmark runs).
        # TRADE-OFF: cancel and shutdown wait for ffmpeg to finish (14.6 s for a 2-hour file on
        # M1); production would run it with Popen and kill it on stop (upgrade when conversion
        # takes more than ~15 s).
        try:
            result = subprocess.run(  # noqa: S603 - fixed argv, paths are server-generated
                [
                    "ffmpeg",
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-nostdin",
                    "-y",
                    "-i",
                    str(source),
                    "-vn",
                    "-af",
                    "aresample=16000,aformat=channel_layouts=mono,dynaudnorm=f=500:g=31",
                    "-ac",
                    "1",
                    "-ar",
                    "16000",
                    "-c:a",
                    "pcm_s16le",
                    str(target),
                ],
                capture_output=True,
                timeout=timeout,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            target.unlink(missing_ok=True)
            raise MediaUnreadable("Converting the audio took too long.") from exc
        if result.returncode != 0:
            target.unlink(missing_ok=True)
            log.info("media.convert_failed", stderr=result.stderr.decode(errors="replace")[-300:])
            raise MediaUnreadable()


def _first_float(*values: object) -> float | None:
    for value in values:
        try:
            return float(value)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            continue
    return None
