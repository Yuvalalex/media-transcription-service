# Every target is also written out in full in the README, for machines without make.
.DEFAULT_GOAL := help
UV ?= uv
MODELS ?= tiny,small
N ?= 40
PRELOAD_PY := from app.config import Settings; from app.engines import build_engine; build_engine(Settings()).load()

.PHONY: help up down logs test e2e browser test-long lint fmt benchmark benchmark-wer preload models tradeoffs docker-build demo

help: ## List targets
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-12s %s\n", $$1, $$2}'

up: ## Build and run on http://localhost:8000
	docker compose up --build -d
	@echo "Open http://localhost:8000 (first start downloads the model; see 'make logs')"

down: ## Stop the service (keeps volumes)
	docker compose down

logs: ## Follow service logs
	docker compose logs -f api

test: ## Unit + integration tests with the fake engine, coverage gate 80%
	$(UV) run pytest --cov --cov-report=term --cov-report=xml --cov-fail-under=80

e2e: ## End-to-end with the real tiny model and a Hebrew FLEURS clip on the ivrit-ai model (downloads ~1.6 GB once)
	$(UV) run pytest -m e2e -o addopts=-ra

browser: ## Drive the UI in headless Chromium (first: uv run playwright install chromium)
	$(UV) run pytest -m browser -o addopts=-ra tests/browser

test-long: ## The 2-hour stress test (slow)
	$(UV) run pytest -m slow -o addopts=-ra

lint: ## ruff check, ruff format --check, mypy --strict
	$(UV) run ruff check .
	$(UV) run ruff format --check .
	$(UV) run mypy

fmt: ## Auto-format and auto-fix
	$(UV) run ruff format .
	$(UV) run ruff check --fix .

benchmark: ## Load time, RTF and WER on jfk.flac: make benchmark MODELS=tiny,small
	$(UV) run python -m scripts.benchmark --models $(MODELS)

benchmark-wer: ## WER/CER/RTF on FLEURS he_il + en_us (real models): make benchmark-wer N=40
	$(UV) run python -m scripts.benchmark fleurs --n $(N)

preload: ## Download the models into the host Hugging Face cache (for running without Docker)
	$(UV) run python -c '$(PRELOAD_PY)'

models: ## Download the models into the Docker hf-cache volume, so 'make up' starts fast
	docker compose run --rm --no-deps api python -c '$(PRELOAD_PY)'

tradeoffs: ## Regenerate the trade-off table in README.md from the TRADE-OFF comments
	$(UV) run python -m scripts.tradeoffs --update README.md

demo: ## Record the README demo (service must be up): docs/demo/demo.mp4 and demo.gif
	$(UV) run python -m scripts.demo.fetch_clips
	$(UV) run python -m scripts.demo.record
	scripts/demo/encode.sh

docker-build: ## Build the image only
	docker build -t media-transcription-service:latest .
