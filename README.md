# Expense Analyzer

Import your bank's CSV exports, get every transaction categorized automatically,
fix categories where needed, and see where your money goes each month.
Everything stays local: data lives in `data/expenses.db` (git-ignored).

## Run

```bash
uv run expenses
```

Then open http://localhost:8501. No bank export at hand? Go to **Import** and click
**Load sample data**.

## Pages

- **Dashboard**: for one month or all months — total income and expenses, the
  expense-to-income ratio and savings rate (against an 80% / 20% target), income and
  expenses by category, budget vs. actual per category, trends for cash flow, expenses
  and income with a simple 3-month forecast, and the biggest expenses. The forecast is
  the average of the last 6 months; the band is their typical variation.
- **Year overview**: yearly income, expenses, net, savings rate and average monthly
  spending (compared with the previous year), income vs. expenses for each month, and a
  category × month table with each category's total, monthly average and share.
- **Transactions**: filter and search, and change any category straight in the
  table. With **Apply changes to the same payee** on, the change also applies to every
  other transaction from that payee and is remembered for future imports.
- **Import**: upload one or more CSV exports. Duplicates are skipped, so
  overlapping exports are fine.
- **Categories**: add your own categories, set a monthly budget per category, forget
  remembered payees, re-run the automatic rules.

## How categories are assigned

Highest priority first:

1. **manual**: you picked it for this transaction
2. **learned**: you picked it for the same payee before
3. **rule**: first matching pattern in [`config/categories.yaml`](config/categories.yaml)
4. **fallback**: "Uncategorized" (expenses) or "Other Income"

Edit `config/categories.yaml` to add your shops and payees, then click
**Re-run automatic categorization** on the Categories page.

**Transfers** between your own accounts are neither income nor spending. Categories
listed under `exclude_from_totals` in `categories.yaml` (by default `Transfers`)
stay visible on the Transactions page but are left out of the month and year
overviews, which show a note with what was left out.

## Supported files

The importer detects the header row, separator (`;` `,` tab), number format
(`1.234,56` / `1,234.56` / `+12,34`), date format (`DD.MM.YYYY`, `YYYY/MM/DD`,
ISO) and encoding (UTF-8 / Windows-1252), and recognises common column names:

- German: `Buchungstag`, `Betrag`, `Beguenstigter/Zahlungspflichtiger`, `Verwendungszweck`, …
- Finnish (OP, Nordea, S-Pankki, Danske Bank): `Kirjauspäivä`, `Pvm`, `Määrä`,
  `Summa`, `Saaja/Maksaja`, `Nimi`, `Saajan nimi`, `Viesti`, `Selitys`, …
- English: `Date`, `Amount`, `Payee`, `Description`, …
If your bank uses other names, add them to `COLUMN_SYNONYMS` in
[`src/expense_analyzer/importer.py`](src/expense_analyzer/importer.py).

## Development

```bash
uv run pytest
uv run python scripts/make_sample.py   # regenerate samples/girokonto_sample.csv
```
