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

## graphify

This project has a knowledge graph at graphify-out/ with god nodes, community structure, and cross-file relationships.

Rules:
- When graphify-out/graph.json exists, run `graphify query "<question>"` before your first grep, search or source-file read for a codebase question, and put this rule in every subagent prompt that explores code. Read raw files only for lines the graph or an earlier read already located. Use `graphify path "<A>" "<B>"` for relationships and `graphify explain "<concept>"` for focused concepts. When the answer is under a Markdown heading, `graphify section "<heading>"` prints that section's text, so the .md need not be opened. These return a scoped subgraph, usually much smaller than GRAPH_REPORT.md or raw grep output.
- If graphify-out/wiki/index.md exists, use it for broad navigation instead of raw source browsing.
- Read graphify-out/GRAPH_REPORT.md only for broad architecture review or when query/path/explain do not surface enough context.
- After modifying code, run `graphify update .` to keep the graph current (AST-only, no API cost).
- A committed graphify-out/graph.json is rewritten whole on every build, so a large diff to it in a pull request is expected. Do not flag it as churn or suggest skipping the graph rebuild or its hooks.
