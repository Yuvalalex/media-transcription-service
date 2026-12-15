# syntax=docker/dockerfile:1.7
# Hugging Face Space image (Docker SDK, free CPU). Same layout as the repo Dockerfile; build from the repo
# root (`docker build -f deploy/hf-space/Dockerfile .`) or from a synced Space repo (deploy/hf-space/sync.sh).
# Space facts (huggingface.co/docs/hub/spaces-sdks-docker): runs as UID 1000, default port 7860,
# disk is ephemeral, /data exists only at runtime (and only with an attached bucket), so we use $HOME.

# ---- build stage: resolve and install locked dependencies into /app/.venv ----
FROM python:3.12-slim AS build
COPY --from=ghcr.io/astral-sh/uv:0.13.9 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project

# ---- final stage: runtime only, ffmpeg, UID 1000 ----
FROM python:3.12-slim
# hadolint ignore=DL3008,DL3005
RUN apt-get update \
    && apt-get upgrade -y \
    && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 1000 user \
    && mkdir -p /home/user/data/tmp /home/user/.cache/huggingface \
    && chown -R user:user /home/user
WORKDIR /app
COPY --from=build /app/.venv /app/.venv
COPY app ./app
# TRADE-OFF: demo limits keep the free CPU Space (2 vCPU, 16 GB) responsive: base model, no Hebrew routing,
# 50 MB / 10 min per upload, one worker. Production would size the model and limits to its hardware.
# TRADE-OFF: the Space disk is ephemeral (jobs and the model cache vanish on restart); production would
# attach persistent storage or an external DB and object store.
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    HOME=/home/user \
    DATA_DIR=/home/user/data \
    TMPDIR=/home/user/data/tmp \
    HF_HOME=/home/user/.cache/huggingface \
    MODEL_NAME=base \
    HEBREW_MODEL_NAME= \
    WORKER_CONCURRENCY=1 \
    MAX_UPLOAD_MB=50 \
    MAX_DURATION_SEC=600
USER 1000
EXPOSE 7860
# TRADE-OFF: one uvicorn worker on purpose (ADR 0001): the model, queue and rate limiter
# live in process memory. Production would scale with a shared queue and separate workers.
CMD ["uvicorn", "app.main:app_factory", "--factory", "--host", "0.0.0.0", "--port", "7860", "--workers", "1", "--no-access-log"]
