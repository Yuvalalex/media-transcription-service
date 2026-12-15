# 0002. faster-whisper, large-v3-turbo, int8 on CPU

Status: Accepted (2026-12-15). Partially superseded by [0013](0013-language-routing.md) (Hebrew routing) and [0014](0014-decoding-profile.md) (decoding settings).

## Context
The assignment requires an open-source model from Hugging Face. The reviewer's machine is unknown and probably has no GPU. Yuval also wants good Hebrew.

## Decision
- Engine: `faster-whisper` (CTranslate2). Default `MODEL_NAME=large-v3-turbo`, `DEVICE=cpu`, `COMPUTE_TYPE=int8`, `vad_filter=True`, `beam_size=5`.
- Hebrew: `MODEL_NAME=ivrit-ai/whisper-large-v3-turbo-ct2` via env var, not the default.
- Language is auto-detected for every model, ivrit-ai included; the user may pick one manually (`DEFAULT_LANGUAGE` empty).
- The engine sits behind `engines/base.py`; `FakeEngine` is the second adapter used by tests.
- A `transformers` engine is not built (it pulls PyTorch, several GB). Pending Yuval's confirmation.

## Consequences
- `large-v3-turbo` downloads `mobiuslabsgmbh/faster-whisper-large-v3-turbo`; the README names it and the OpenAI original.
- GPU is optional through `Dockerfile.gpu` (CUDA 12 + cuDNN 9) and `docker-compose.gpu.yml`.
- Model licences (conversion repo, ivrit-ai) must be checked on their HF cards before submission.
- Slow machines: README recommends `MODEL_NAME=small`, backed by the benchmark.
