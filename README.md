# Cost Analyzer

A single-user web app that runs only on your machine. Import bank CSV exports, get every
transaction categorized, fix categories during import, see where your money goes, and get a
ranked list of concrete savings opportunities.

- **Private**: binds to `127.0.0.1`, no telemetry, no external calls. Data lives in
  `~/.cost-analyzer/data.db`. The optional local AI (Ollama) is off by default.
- **Traceable**: every number on screen opens the transactions behind it with one click.
- **Reversible**: original CSV files are never modified; every import can be undone.

Full specification: [docs/SPEC.md](docs/SPEC.md).

## Start it locally

One-time setup, in the terminal (needs [Homebrew](https://brew.sh)):

```bash
brew install uv node pnpm
git clone https://github.com/steve-keks/expense-analyzer.git
cd expense-analyzer
make install
```

Every time you want to use the app, from the project folder:

```bash
make run
```

Then open http://127.0.0.1:8000 in your browser. Keep the terminal window open while you use
the app and press `Ctrl+C` to stop it. Your imported transactions are kept between runs.

For development, `make dev` runs FastAPI on :8000 (auto-reload) and Vite on
http://127.0.0.1:5173 (proxying `/api`).

Want to look around first? `make demo` fills a separate database
(`~/.cost-analyzer-demo`) with five years of synthetic transactions.

## What's inside

| Page | What it does |
| --- | --- |
| **Import** | Drag & drop CSVs. Encoding, delimiter, header row and number format are detected; known formats match a saved *bank profile*, unknown ones get a mapping wizard with live preview. Duplicates are skipped, so overlapping exports are safe. Review categories grouped by merchant (keyboard-first) before anything is written. |
| **Dashboard** | KPI strip vs. 12-month average, monthly trend, category treemap, cash-flow Sankey, this month vs. average, top merchants with sparklines, recurring payment calendar. Global filters for range, accounts, categories and essential vs. discretionary. |
| **Transactions** | Search, filter, inline category edit ("apply to all from this merchant?" + "create a rule?"), bulk recategorize, notes, exclude one-offs from analysis. |
| **Savings** | Seven explicit rules (subscriptions, budget overrun, spending creep, frequent small purchases, fees, eating out share, rising fixed bills), each with formula, EUR/year and its transactions. Dismiss, snooze, mark done (with realized-savings tracking), and a what-if simulator. |
| **Rules** | Your rules and corrections, ordered by priority with hit counts; the ~270 built-in merchant rules. |
| **Settings** | Preferences (targets, protected categories, thresholds), category management (rename, recolor, re-parent, merge, budgets), accounts and bank profiles, backup export/restore, local AI. |

## Categorization

First hit wins: **transfers** (own accounts or an opposite amount in another account within
3 days) → **your rules** → **learned merchants** (from your corrections) → **built-in rules**
→ **local LLM** (optional, always needs review) → uncategorized. Manual categories are never
overwritten.

## Development

```bash
make test      # pytest + vitest
make lint      # ruff, mypy, tsc, eslint, prettier
make e2e       # Playwright: import -> review -> dashboard on a clean database
make api-types # regenerate the TypeScript client from FastAPI's OpenAPI schema
```

Parser fixtures (anonymized) live in `backend/tests/fixtures/`.
