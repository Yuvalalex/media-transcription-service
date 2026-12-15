# Every target is also written out in full in the README, for machines without make.
.DEFAULT_GOAL := help
UV ?= uv

.PHONY: help up down logs test e2e test-long lint fmt docker-build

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

e2e: ## End-to-end with the real tiny model (downloads it once)
	$(UV) run pytest -m e2e -o addopts=-ra

test-long: ## The 2-hour stress test (slow)
	$(UV) run pytest -m slow -o addopts=-ra

lint: ## ruff check, ruff format --check, mypy --strict
	$(UV) run ruff check .
	$(UV) run ruff format --check .
	$(UV) run mypy

fmt: ## Auto-format and auto-fix
	$(UV) run ruff format .
	$(UV) run ruff check --fix .

docker-build: ## Build the image only
	docker build -t media-transcription-service:latest .
