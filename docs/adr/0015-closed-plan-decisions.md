# 0015. Plan decisions closed at approval

Status: Accepted (2026-12-15). Yuval approved the plan with its recommendations ("build it"). This ADR records the items that were still open in [the ADR index](README.md).

## Decision
| Plan item | Decision |
|-----------|----------|
| 3. `transformers` engine | Not built. The `Engine` contract stays; the README explains how one would plug in. |
| 8. OpenAI-compatible endpoint | Optional stage 7, only after everything else is green. |
| 9. Speaker diarization | README "next steps" only (pyannote needs PyTorch and an HF token). |
| 14. Hebrew benchmark set | 20 utterances from FLEURS `he_il` test; English from LJSpeech/jfk. |
| 15. Repo licence | MIT. |
| Ideas: synced player, live text, term dictionary (`hotwords`), confidence flags, content cache, JSON export | Built (stage 5; engine parts in stage 2). |
| Ideas: Hebrew+English in one sentence | Dropped by Yuval. |
| Ideas: transcript search, microphone recording, hallucination guard | Only if time is left. |
| Ideas: subtitle lint, webhook | README only. |

## Consequences
The content cache touches intake and the job lifecycle, so it gets its own ADR when it is built.
