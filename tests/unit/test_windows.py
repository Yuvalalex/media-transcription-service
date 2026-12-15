from __future__ import annotations

import itertools

from app.engines.windows import Window, plan_windows


def plan(spans: list[tuple[float, float]], first_max: float = 8.0, max_len: float = 28.0):  # type: ignore[no-untyped-def]
    return plan_windows(spans, first_max=first_max, max_len=max_len)


def test_no_speech_plans_no_windows() -> None:
    assert plan([]) == []


def test_one_short_span_becomes_one_window_padded_into_the_silence() -> None:
    assert plan([(5.0, 6.0)]) == [Window(0, 4.8, 6.2)]


def test_padding_never_goes_before_the_start_of_the_audio() -> None:
    assert plan([(0.1, 1.0)])[0].start == 0.0


def test_first_window_is_capped_at_first_max_and_the_rest_use_max_len() -> None:
    spans = [(0.0, 3.0), (4.0, 7.0), (8.0, 11.0), (12.0, 15.0)]

    windows = plan(spans)

    assert [(w.index, round(w.start), round(w.end)) for w in windows] == [(0, 0, 7), (1, 8, 15)]


def test_a_span_longer_than_first_max_is_split_hard_then_at_max_len() -> None:
    windows = plan([(0.0, 70.0)])

    assert [round(w.end - w.start, 3) for w in windows] == [8.0, 28.0, 28.0, 6.2]
    assert windows[0].end == windows[1].start


def test_spans_pack_into_windows_cut_only_between_spans() -> None:
    spans = [(i * 10.0, i * 10.0 + 9.0) for i in range(1, 10)]  # nine 9 s spans, 1 s apart

    windows = plan(spans, first_max=12.0)

    cuts = {w.start for w in windows[1:]}
    assert all(any(abs(c - s) <= 0.21 for s, _ in spans) for c in cuts)
    assert all(w.end - w.start <= 28.0 for w in windows)
    assert [w.index for w in windows] == list(range(len(windows)))


def test_windows_are_ordered_and_never_overlap() -> None:
    spans = [(1.0, 2.0), (2.1, 5.0), (5.1, 9.0), (9.05, 20.0), (40.0, 41.0)]

    windows = plan(spans)

    for before, after in itertools.pairwise(windows):
        assert before.end <= after.start
    assert windows[-1].start >= windows[-2].end


def test_every_window_stays_within_its_cap_including_padding() -> None:
    windows = plan([(0.0, 8.0), (8.0, 36.0)])

    assert windows[0].end - windows[0].start <= 8.0
    assert all(w.end - w.start <= 28.0 for w in windows[1:])
