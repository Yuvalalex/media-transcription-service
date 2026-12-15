# 0020. Auto context: hotwords derived from a quick draft of the first minute

Status: Accepted, off by default (2026-12-15). The first A/B (below) showed no WER gain and twice the time on short clips, so it stays off until a code-switched benchmark shows a gain. Builds on [0002](0002-engine-and-model.md) (faster-whisper `hotwords`) and [0016](0016-content-cache.md) (content key).

## Context
Whisper spells names and jargon (ArcGIS, Kubernetes, a person's name) better when the prompt contains them. Users can type them as hotwords at upload, but most do not know the terms in advance or do not bother. This matters most for Hebrew recordings with English terms inside them.

## Decision
- **Where.** `domain/context.py` holds `extract_terms(text, max_terms=20)`: pure regex heuristics, order of first appearance, deduplicated case-insensitively. `FasterWhisperEngine` gets `auto_context` (from `AUTO_CONTEXT`, default `false`); `build_engine` passes it to both whisper engines. Nothing else changes in the layers.
- **Draft.** In `transcribe`, when `auto_context` is on and the job has no hotwords, the engine decodes the first `AUTO_CONTEXT_SECONDS` (60) of the already-read samples with `self._model` (never the batched pipeline): the requested language, `beam_size=1`, VAD on, `condition_on_previous_text=False`, no word timestamps, no hotwords.
- **Extract.** Terms are Latin-script names, acronyms, camelCase, tokens that mix digits and letters, capitalized words that do not start a sentence, and runs of capitalized words ("Ada Lovelace"). Lowercase Latin words count only when they sit next to non-Latin letters (English inside Hebrew). A small English stoplist and tokens under 2 characters are dropped. Hebrew words are never extracted: Hebrew has no capitalization signal, and prompting every Hebrew word would bias the decoder.
- **Feed.** The terms are joined with `", "` and passed as `hotwords` to the real pass. faster-whisper encodes `" " + hotwords.strip()` as free text after `<|startofprev|>` and keeps at most `max_length // 2 - 1` = 223 tokens, cutting the rest silently; the separator is therefore only a tokenization choice, and a comma reads as a list. The joined string is capped at 300 characters by dropping trailing terms, which stays under the token limit for Latin text.
- **User wins.** Hotwords typed by the user skip the draft entirely.
- **Stop.** `should_stop` is checked after the draft (ADR 0007).
- **Log.** `engine.auto_context` with `terms_count`, `terms` and `draft_sec`.
- **Cache.** `settings.auto_context` is part of the content key (ADR 0016): a transcript made with auto context can differ.

## Alternatives rejected
- **LLM keyword extraction.** A second model, an API dependency and latency for a list a regex gets mostly right.
- **The whole draft as `initial_prompt`.** Errors in the draft would be fed back as truth and repeated, and the prompt would eat the context window.
- **A NER model.** A new dependency and weights to download, weak on Hebrew text with English fragments, for a gain nobody has measured.

## Consequences
- Cost: up to 60 s of audio is decoded twice, the first time at beam 1. Marked `TRADE-OFF` in the engine; production would reuse the draft or use a dedicated keyword model.
- Risk: a wrong term in the draft biases the real pass towards it. Mitigations: the user's hotwords override it, it is off by default, and the A/B run below gates turning it on.
- Limit: only the first minute is listened to; a name that first appears later is not covered.
- Limit: a Hebrew recording with no Latin terms gets no hotwords, so the draft was wasted time.

## Measurement
`uv run python -m scripts.benchmark fleurs --auto-context --out docs/benchmarks/fleurs-auto-context.json` writes the same JSON with `"auto_context": true` per run, so it can be compared with the baseline run. Turn it on by default only if WER does not rise and the added time is acceptable.

First A/B, 2026-12-15, GitHub Actions `ubuntu-latest` (4 vCPU), FLEURS test split, 20 clips per language, seed 0, beam 5, int8:

| Language | Model | WER off | WER on | RTF off | RTF on |
|----------|-------|---------|--------|---------|--------|
| he | ivrit-ai/whisper-large-v3-turbo-ct2 | 17.9% [13.0, 22.5] | 17.9% [13.0, 22.5] | 1.40 | 2.74 |
| en | large-v3-turbo | 4.9% [2.5, 7.6] | 5.1% [2.8, 7.8] | 1.12 | 2.30 |

Reading: Hebrew FLEURS has almost no Latin terms, so no hotwords came out and the text is identical; the draft is pure cost. English moved by 0.2 points, inside the interval. FLEURS clips are about 10 s, shorter than the 60 s draft, so the time roughly doubles; on a long file the draft is a fixed cost of about one minute of audio at beam 1. FLEURS has no Hebrew speech with English terms, which is the case this feature is for, so this run can only show it does no harm to WER, not that it helps.

## Tests (red first)
`tests/unit/test_context.py` (extraction rules), `tests/unit/test_auto_context.py` (a stub model: draft terms become hotwords, user hotwords skip the draft, off runs no draft, stop after the draft), and `test_changed_cache_key_field_misses_the_cache[auto_context]`.
