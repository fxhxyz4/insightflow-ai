.DEFAULT_GOAL := help
.PHONY: help install env test lint format clean check ingest snapshot restore classify daily label \
        eval-classify eval-jev compare eval-agent eval-agent-legacy tables chat web up web-up down logs

help:
	@grep -E '^[a-z-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-18s %s\n", $$1, $$2}'

install: ## install dependencies into the active venv
	pip install -r requirements.txt

env: ## create .env from .env.example
	test -f .env || cp .env.example .env

test: ## run tests
	python -m pytest -q

lint: ## ruff checks (same as CI)
	ruff check . && ruff format --check .

format: ## fix and format code with ruff
	ruff check --fix . && ruff format .

clean: ## remove caches and trial runs
	find . -type d \( -name __pycache__ -o -name .pytest_cache -o -name .ruff_cache -o -name .ipynb_checkpoints \) -prune -exec rm -rf {} +
	rm -rf eval/results/trial

check: ## test RSS feeds, saves nothing
	python -m src.ingest --check

ingest: ## collect news
	python -m src.ingest

snapshot: ## freeze data into data/snapshot
	python -m src.ingest --snapshot

restore: ## rebuild news.db from the latest snapshot
	python -m src.ingest --restore

classify: ## classify and build the digest without collecting
	python -m src.run_daily --no-ingest

daily: ## collect + classify + report
	python -m src.run_daily

label: ## hand labelling CLI
	python -m eval.label_cli

eval-classify: ## classifiers vs baseline
	python -m eval.eval_classify --models phi qwen3 jev

eval-jev: ## Jev only
	python -m eval.eval_classify --models jev

compare: ## bootstrap confidence intervals
	python -m eval.compare

eval-agent: ## agent with tools vs without
	python -m eval.eval_agent --models phi qwen3

eval-agent-legacy: ## agent before the fallback fix
	python -m eval.eval_agent --models phi qwen3 --legacy

tables: ## tables for the report
	python -m eval.make_tables

chat: ## terminal chat with the agent
	python -m src.chat --trace

web: ## web UI on http://127.0.0.1:8000
	python -m web

up: ## docker: scheduler
	docker compose up -d --build scheduler

web-up: ## docker: web UI
	docker compose up -d --build web

down: ## docker: stop all
	docker compose down

logs: ## docker: follow logs
	docker compose logs -f --tail 50
