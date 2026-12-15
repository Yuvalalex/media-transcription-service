"""Export formats: pure renderings of a transcript for download."""

from __future__ import annotations

from collections.abc import Callable
from typing import Final, Literal

from app.domain.models import Segment, Transcript

ExportFormat = Literal["txt", "srt", "vtt", "json"]

MEDIA_TYPES: Final[dict[str, str]] = {
    "txt": "text/plain; charset=utf-8",
    "srt": "application/x-subrip; charset=utf-8",
    "vtt": "text/vtt; charset=utf-8",
    "json": "application/json",
}


def format_timestamp(seconds: float, separator: str) -> str:
    """`HH:MM:SS{sep}mmm`; rounds to the millisecond first so 59.9996 becomes 01:00.000."""
    total_ms = max(0, round(seconds * 1000))
    hours, rest = divmod(total_ms, 3_600_000)
    minutes, rest = divmod(rest, 60_000)
    secs, millis = divmod(rest, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}{separator}{millis:03d}"


def _cue_text(segment: Segment) -> str:
    # A blank line or "-->" inside cue text would end or corrupt the cue.
    return " ".join(segment.text.split()).replace("-->", "->")


def to_txt(transcript: Transcript) -> str:
    return f"{transcript.text}\n" if transcript.text else ""


def to_srt(transcript: Transcript) -> str:
    cues = [
        f"{index}\n{format_timestamp(s.start, ',')} --> {format_timestamp(s.end, ',')}\n"
        f"{_cue_text(s)}\n"
        for index, s in enumerate(transcript.segments, start=1)
    ]
    return "\n".join(cues)


def to_vtt(transcript: Transcript) -> str:
    cues = [
        f"{format_timestamp(s.start, '.')} --> {format_timestamp(s.end, '.')}\n{_cue_text(s)}\n"
        for s in transcript.segments
    ]
    return "\n".join(["WEBVTT\n", *cues])


def to_json(transcript: Transcript) -> str:
    return transcript.model_dump_json(indent=2)


_RENDERERS: Final[dict[str, Callable[[Transcript], str]]] = {
    "txt": to_txt,
    "srt": to_srt,
    "vtt": to_vtt,
    "json": to_json,
}


def render(transcript: Transcript, export_format: str) -> str:
    try:
        renderer = _RENDERERS[export_format]
    except KeyError:
        raise ValueError(f"Unknown export format: {export_format}") from None
    return renderer(transcript)
