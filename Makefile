# Cost Analyzer — local-only. Everything binds to 127.0.0.1.
SHELL := /bin/bash
BACKEND := backend
FRONTEND := frontend

.PHONY: install dev run build test test-backend test-frontend e2e lint fmt api-types demo clean

install:
	cd $(BACKEND) && uv sync
	cd $(FRONTEND) && pnpm install

## FastAPI on :8000 with reload + Vite on :5173 (proxies /api)
dev:
	@trap 'kill 0' EXIT; \
	(cd $(BACKEND) && uv run uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload) & \
	(cd $(FRONTEND) && pnpm dev) & \
	wait

build:
	cd $(FRONTEND) && pnpm build

## Build the frontend and serve everything from FastAPI on one port
run: build
	cd $(BACKEND) && uv run uvicorn app.main:app --host 127.0.0.1 --port 8000

test: test-backend test-frontend

test-backend:
	cd $(BACKEND) && uv run pytest -q

test-frontend:
	cd $(FRONTEND) && pnpm test

## End-to-end: import -> review -> dashboard against a fresh, throwaway database
e2e: build
	cd $(FRONTEND) && pnpm exec playwright test

lint:
	cd $(BACKEND) && uv run ruff check . && uv run ruff format --check . && uv run mypy app
	cd $(FRONTEND) && pnpm exec tsc --noEmit -p . && pnpm lint

fmt:
	cd $(BACKEND) && uv run ruff check --fix . && uv run ruff format .
	cd $(FRONTEND) && pnpm fmt

## Regenerate the TypeScript client types from FastAPI's OpenAPI schema
api-types:
	cd $(FRONTEND) && pnpm api-types

## Fill a separate demo database with 5 years of synthetic data, then serve it
demo: build
	cd $(BACKEND) && COST_ANALYZER_DATA_DIR=$$HOME/.cost-analyzer-demo uv run python -m app.synthetic --rows 20000 --years 5
	cd $(BACKEND) && COST_ANALYZER_DATA_DIR=$$HOME/.cost-analyzer-demo uv run uvicorn app.main:app --host 127.0.0.1 --port 8000

clean:
	rm -rf $(FRONTEND)/dist $(FRONTEND)/test-results $(FRONTEND)/playwright-report
