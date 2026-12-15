"""extract_terms turns a draft transcript into hotwords: names and terms, never plain words."""

from __future__ import annotations

from app.domain.context import extract_terms


def test_latin_terms_inside_hebrew_text_are_extracted() -> None:
    text = "אנחנו משתמשים ב ArcGIS וב-Kubernetes על שרת cloud חדש"
    assert extract_terms(text) == ["ArcGIS", "Kubernetes", "cloud"]


def test_hebrew_only_text_yields_no_terms() -> None:
    assert extract_terms("שלום לכולם, היום נדבר על הכלכלה של המדינה 2024") == []


def test_sentence_initial_words_are_not_proper_nouns() -> None:
    assert extract_terms("Today we met Ada in Paris. Then we left.") == ["Ada", "Paris"]


def test_capitalized_runs_stay_together() -> None:
    assert extract_terms("We read about Ada Lovelace and Charles Babbage.") == [
        "Ada Lovelace",
        "Charles Babbage",
    ]


def test_acronyms_are_kept() -> None:
    assert extract_terms("the GIS team called the API with OAuth2 tokens") == [
        "GIS",
        "API",
        "OAuth2",
    ]


def test_tokens_mixing_digits_and_letters_are_kept_but_ordinals_are_not() -> None:
    assert extract_terms("a B2B deal over 5G, with GPT-4 and Node.js on the 3rd day") == [
        "B2B",
        "5G",
        "GPT-4",
        "Node.js",
    ]


def test_stop_words_and_single_letters_are_dropped() -> None:
    assert extract_terms("We think the plan is good, said I. A day. And then The end") == []


def test_plain_lowercase_english_words_are_not_terms() -> None:
    assert extract_terms("we talked about the weather and about lunch") == []


def test_terms_are_deduplicated_case_insensitively_keeping_the_first_spelling() -> None:
    assert extract_terms("we use Kubernetes, kubernetes and KUBERNETES daily") == ["Kubernetes"]


def test_terms_keep_the_order_of_first_appearance() -> None:
    assert extract_terms("see Zurich then Oslo then Zurich then Bern") == ["Zurich", "Oslo", "Bern"]


def test_terms_are_capped() -> None:
    text = "we visited " + ", ".join(f"City{chr(97 + i)}x" for i in range(10))
    assert len(extract_terms(text, max_terms=4)) == 4
    assert len(extract_terms(text)) == 10
