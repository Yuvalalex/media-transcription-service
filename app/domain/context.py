"""Pick names and terms from a draft transcript to use as hotwords (ADR 0020).

Pure heuristics, no model. Limits: Hebrew words are never extracted (no capitalization signal);
only Latin-script names, acronyms, camelCase and digit-mixed tokens, plus lowercase Latin words
sitting next to non-Latin text. Terms come back in order of first appearance.
"""

from __future__ import annotations

import re

_LATIN = "A-Za-zÀ-ÖØ-öø-ɏ"
_TOKEN = re.compile(rf"[{_LATIN}0-9]+(?:[.\-][{_LATIN}0-9]+)*")
_LATIN_LETTER = re.compile(rf"[{_LATIN}]")
_ORDINAL = re.compile(r"\d+(?:st|nd|rd|th|am|pm)", re.IGNORECASE)
_SENTENCE_END = ".!?:;\n…"
_SKIPPABLE = " \t\"'(\N{LEFT DOUBLE QUOTATION MARK}\N{LEFT SINGLE QUOTATION MARK}"
_STOP_WORDS = frozenset(
    [
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "but",
        "by",
        "for",
        "from",
        "had",
        "has",
        "have",
        "he",
        "her",
        "his",
        "i",
        "if",
        "in",
        "is",
        "it",
        "its",
        "me",
        "my",
        "no",
        "not",
        "of",
        "on",
        "or",
        "our",
        "she",
        "so",
        "that",
        "the",
        "their",
        "them",
        "then",
        "there",
        "they",
        "this",
        "to",
        "us",
        "was",
        "we",
        "were",
        "what",
        "when",
        "which",
        "who",
        "will",
        "with",
        "you",
        "your",
        "yes",
        "okay",
        "well",
        "now",
        "just",
        "also",
        "very",
    ]
)


def extract_terms(text: str, max_terms: int = 20) -> list[str]:
    """Names, acronyms and Latin terms in `text`, deduplicated, in order of first appearance."""
    terms: list[str] = []
    seen: set[str] = set()
    run: list[str] = []  # consecutive Capitalized words, kept together as one name
    run_initial = False
    run_end = -1

    def add(term: str) -> None:
        if term.lower() not in seen:
            seen.add(term.lower())
            terms.append(term)

    def flush() -> None:
        # A lone sentence-initial word is just capitalized by grammar; two or more are a name.
        if len(run) >= 2 or (run and not run_initial):
            add(" ".join(run))
        run.clear()

    for match in _TOKEN.finditer(text):
        token = match.group()
        if len(token) < 2 or not any(c.isalpha() for c in token) or _ORDINAL.fullmatch(token):
            flush()
            continue
        has_digit = any(c.isdigit() for c in token)
        if has_digit or any(c.isupper() for c in token[1:]):  # B2B, 5G, GIS, ArcGIS
            flush()
            add(token)
            continue
        if token.lower() in _STOP_WORDS:
            flush()
            continue
        if _next_to_foreign_letters(text, match.start(), match.end()):  # Latin inside Hebrew
            flush()
            add(token)
            continue
        if not token[0].isupper():
            flush()
            continue
        if run and match.start() != run_end + 1:
            flush()
        if not run:
            run_initial = _starts_sentence(text, match.start())
        run.append(token)
        run_end = match.end()
    flush()
    return terms[:max_terms]


def _starts_sentence(text: str, start: int) -> bool:
    i = start
    while i > 0 and text[i - 1] in _SKIPPABLE:
        i -= 1
    return i == 0 or text[i - 1] in _SENTENCE_END


def _next_to_foreign_letters(text: str, start: int, end: int) -> bool:
    before = text[:start].rstrip(" ")[-1:]
    after = text[end:].lstrip(" ")[:1]
    return any(c.isalpha() and not _LATIN_LETTER.match(c) for c in (before, after))
