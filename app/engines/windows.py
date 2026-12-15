"""Plan acoustic windows from speech spans (ADR 0020). Pure: no audio, no IO."""

from __future__ import annotations

from dataclasses import dataclass

PAD_SEC = 0.2  # Whisper cuts words at hard edges; a little silence on each side keeps them whole


@dataclass(frozen=True, slots=True)
class Window:
    index: int
    start: float
    end: float


def plan_windows(
    speech_spans: list[tuple[float, float]], *, first_max: float, max_len: float
) -> list[Window]:
    """Pack consecutive speech spans into windows, cutting between spans.

    Window 0 is at most `first_max` seconds so it decodes fastest; the others at most `max_len`.
    A span longer than its window is split hard. Padding never overlaps a neighbour or
    pushes a window past its cap.
    """
    groups: list[list[float]] = []
    current: list[float] | None = None
    for span_start, end in (span for span in speech_spans if span[1] > span[0]):
        start = span_start  # moves right as a long span is split
        while True:
            cap = first_max if not groups else max_len
            if current is None:
                current = [start, start]
            if end - current[0] <= cap:
                current[1] = end
                break
            if current[1] > current[0]:  # a cut between spans
                groups.append(current)
                current = None
                continue
            groups.append([start, start + cap])  # one span longer than a window: hard split
            start += cap
            current = None
    if current is not None:
        groups.append(current)

    windows: list[Window] = []
    for index, (start, end) in enumerate(groups):
        room = max(0.0, (first_max if index == 0 else max_len) - (end - start)) / 2
        before = start if index == 0 else (start - groups[index - 1][1]) / 2
        after = PAD_SEC if index == len(groups) - 1 else (groups[index + 1][0] - end) / 2
        windows.append(
            Window(
                index,
                round(start - min(PAD_SEC, room, before), 3),
                round(end + min(PAD_SEC, room, after), 3),
            )
        )
    return windows
