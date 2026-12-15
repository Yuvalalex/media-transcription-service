from __future__ import annotations

from pathlib import Path

from scripts.wer_metrics import (
    bootstrap_wer_ci,
    normalize_english,
    normalize_hebrew,
    read_fleurs_tsv,
    sample_clips,
)


def test_hebrew_niqqud_is_deleted_not_spaced() -> None:
    assert normalize_hebrew("שָׁלוֹם עוֹלָם") == "שלום עולם"


def test_hebrew_acronym_quote_variants_are_equal() -> None:
    assert normalize_hebrew('צה"ל') == normalize_hebrew("צה״ל") == normalize_hebrew("צהל") == "צהל"


def test_hebrew_maqaf_and_hyphen_split_words() -> None:
    assert normalize_hebrew("בית־ספר בית-ספר") == "בית ספר בית ספר"


def test_hebrew_punctuation_becomes_space_and_digits_stay() -> None:
    assert normalize_hebrew('הוא אמר: "שלום", ב-2020!') == "הוא אמר שלום ב 2020"


def test_hebrew_surrounding_quotes_are_not_inside_a_word() -> None:
    assert normalize_hebrew('"שלום"') == "שלום"


def test_english_normalizer_lowercases_and_drops_punctuation() -> None:
    assert normalize_english("Hello, World!") == "hello world"


def test_read_fleurs_tsv_handles_quoted_fields_and_ragged_tails(tmp_path: Path) -> None:
    tsv = tmp_path / "test.tsv"
    tsv.write_text(
        '1\ta.wav\tsaid "hi", ok\tsaid hi ok\tx\ty\n2\tb.wav\tplain\tplain\tx\ty\t\n',
        encoding="utf-8",
    )
    rows = read_fleurs_tsv(tsv)
    assert [(r.sentence_id, r.wav, r.reference) for r in rows] == [
        ("1", "a.wav", 'said "hi", ok'),
        ("2", "b.wav", "plain"),
    ]


def test_sample_clips_is_deterministic_and_one_clip_per_sentence(tmp_path: Path) -> None:
    tsv = tmp_path / "test.tsv"
    lines = [f"{i % 5}\tf{i}.wav\tt{i % 5}\tt\tx\ty" for i in range(20)]
    tsv.write_text("\n".join(lines) + "\n", encoding="utf-8")
    rows = read_fleurs_tsv(tsv)
    first = sample_clips(rows, n=3, seed=0)
    assert first == sample_clips(rows, n=3, seed=0)
    assert len({c.sentence_id for c in first}) == 3
    assert all(c.wav == f"f{c.sentence_id}.wav" for c in first)  # first row of each id wins
    assert len(sample_clips(rows, n=99, seed=0)) == 5


def test_bootstrap_ci_brackets_the_corpus_wer_and_is_reproducible() -> None:
    refs = ["a b c d"] * 10
    hyps = ["a b c d"] * 5 + ["a b c x"] * 5
    low, high = bootstrap_wer_ci(refs, hyps, n_boot=200, seed=0)
    assert 0.0 <= low <= 0.125 <= high <= 0.25
    assert (low, high) == bootstrap_wer_ci(refs, hyps, n_boot=200, seed=0)


def test_bootstrap_ci_is_zero_width_for_perfect_transcripts() -> None:
    assert bootstrap_wer_ci(["a b"] * 4, ["a b"] * 4, n_boot=50, seed=0) == (0.0, 0.0)
