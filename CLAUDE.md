# Cost Analyzer
Local-only personal finance app. Full spec: docs/SPEC.md. Read the relevant section before each task.

## Rules
- Never add network calls, telemetry or cloud services. Bind servers to 127.0.0.1.
- Money is integer cents (EUR). Never use floats for amounts.
- Never modify files in backend/tests/fixtures/. Never commit real bank data.
- Every new endpoint gets a pytest test; every parser change runs against all fixtures.
- Run `make test` and `make lint` before saying a task is done.

## Commands
- make dev / make run / make test / make lint / make fmt / make e2e / make api-types
- Backend: uv run pytest -q ; frontend: pnpm test, pnpm exec playwright test

## Stack
FastAPI, SQLModel, SQLite, Alembic, pandas | React, TS, Vite, TanStack Table, ECharts, Tailwind, shadcn/ui

## Layout
- backend/app/importers: sniff (encoding/delimiter/header), profiles (mapping + row parsing), normalize, dedup, pipeline (stage/commit)
- backend/app/categorize: taxonomy + seed rules, cascade engine, optional Ollama fallback
- backend/app/insights: recurring detection, the 7 savings rules (pure functions), service glue
- backend/app/analytics.py: dashboard aggregations; backend/app/api: routers
- frontend/src/pages: Dashboard, Transactions, Import, Savings, Rules, Settings
- Data: ~/.cost-analyzer/data.db (override with COST_ANALYZER_DATA_DIR)
