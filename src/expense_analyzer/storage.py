"""SQLite storage for transactions, learned payee rules and custom categories."""

from __future__ import annotations

import hashlib
import sqlite3
from datetime import datetime
from pathlib import Path

import pandas as pd

from .categorize import Categorizer, payee_key

SCHEMA = """
CREATE TABLE IF NOT EXISTS transactions (
    id          TEXT PRIMARY KEY,
    date        TEXT NOT NULL,
    amount      REAL NOT NULL,
    payee       TEXT NOT NULL,
    description TEXT NOT NULL,
    account     TEXT NOT NULL,
    category    TEXT NOT NULL,
    source      TEXT NOT NULL,   -- manual | learned | rule | fallback
    imported_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS payee_rules (
    payee_key TEXT PRIMARY KEY,
    category  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS custom_categories (
    name TEXT PRIMARY KEY
);
CREATE TABLE IF NOT EXISTS budgets (
    category TEXT PRIMARY KEY,
    monthly  REAL NOT NULL   -- planned spending per month, in euros
);
"""


def connect(path: str | Path) -> sqlite3.Connection:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.executescript(SCHEMA)
    return conn


def _fingerprints(df: pd.DataFrame) -> list[str]:
    """Stable ids, so importing an overlapping export twice adds nothing.

    Identical rows inside one file (two coffees, same day, same price) get an
    occurrence number so both are kept.
    """
    seen: dict[str, int] = {}
    ids = []
    for row in df.itertuples(index=False):
        base = f"{row.account}|{row.date:%Y-%m-%d}|{row.amount:.2f}|{row.payee}|{row.description}"
        seen[base] = seen.get(base, 0) + 1
        ids.append(hashlib.sha1(f"{base}|{seen[base]}".encode()).hexdigest()[:16])
    return ids


def add_transactions(
    conn: sqlite3.Connection, df: pd.DataFrame, categorizer: Categorizer
) -> tuple[int, int]:
    """Insert new transactions with automatic categories. Returns (added, skipped)."""
    now = datetime.now().isoformat(timespec="seconds")
    rows = []
    for tx_id, row in zip(_fingerprints(df), df.itertuples(index=False)):
        category, source = categorizer.categorize(row.payee, row.description, row.amount)
        rows.append(
            (tx_id, f"{row.date:%Y-%m-%d}", row.amount, row.payee, row.description,
             row.account, category, source, now)
        )
    before = conn.total_changes
    conn.executemany("INSERT OR IGNORE INTO transactions VALUES (?,?,?,?,?,?,?,?,?)", rows)
    conn.commit()
    added = conn.total_changes - before
    return added, len(rows) - added


def load_transactions(conn: sqlite3.Connection) -> pd.DataFrame:
    df = pd.read_sql_query("SELECT * FROM transactions ORDER BY date DESC, payee", conn)
    df["date"] = pd.to_datetime(df["date"])
    return df


def learned_rules(conn: sqlite3.Connection) -> dict[str, str]:
    return dict(conn.execute("SELECT payee_key, category FROM payee_rules").fetchall())


def delete_learned_rule(conn: sqlite3.Connection, key: str) -> None:
    conn.execute("DELETE FROM payee_rules WHERE payee_key = ?", (key,))
    conn.commit()


def custom_categories(conn: sqlite3.Connection) -> list[str]:
    return [name for (name,) in conn.execute("SELECT name FROM custom_categories ORDER BY name")]


def add_custom_category(conn: sqlite3.Connection, name: str) -> None:
    conn.execute("INSERT OR IGNORE INTO custom_categories VALUES (?)", (name.strip(),))
    conn.commit()


def budgets(conn: sqlite3.Connection) -> dict[str, float]:
    return dict(conn.execute("SELECT category, monthly FROM budgets").fetchall())


def set_budgets(conn: sqlite3.Connection, monthly: dict[str, float]) -> None:
    """Replace all budgets. Categories with no or zero budget are removed."""
    conn.execute("DELETE FROM budgets")
    conn.executemany(
        "INSERT INTO budgets VALUES (?, ?)",
        [(category, float(amount)) for category, amount in monthly.items() if amount and amount > 0],
    )
    conn.commit()


def set_category(
    conn: sqlite3.Connection, tx_id: str, category: str, remember_payee: bool = True
) -> int:
    """Set a transaction's category by hand.

    With ``remember_payee`` the choice is also stored as a payee rule and
    applied to every other automatically categorized transaction from the same
    payee. Returns how many other transactions changed.
    """
    conn.execute(
        "UPDATE transactions SET category = ?, source = 'manual' WHERE id = ?", (category, tx_id)
    )
    changed = 0
    if remember_payee:
        (payee,) = conn.execute("SELECT payee FROM transactions WHERE id = ?", (tx_id,)).fetchone()
        key = payee_key(payee)
        conn.execute("INSERT OR REPLACE INTO payee_rules VALUES (?, ?)", (key, category))
        for other_id, other_payee in conn.execute(
            "SELECT id, payee FROM transactions WHERE source != 'manual' AND id != ?", (tx_id,)
        ).fetchall():
            if payee_key(other_payee) == key:
                conn.execute(
                    "UPDATE transactions SET category = ?, source = 'learned' WHERE id = ?",
                    (category, other_id),
                )
                changed += 1
    conn.commit()
    return changed


def recategorize(conn: sqlite3.Connection, categorizer: Categorizer) -> int:
    """Re-run automatic categorization on everything not set by hand."""
    rows = conn.execute(
        "SELECT id, payee, description, amount FROM transactions WHERE source != 'manual'"
    ).fetchall()
    for tx_id, payee, description, amount in rows:
        category, source = categorizer.categorize(payee, description, amount)
        conn.execute(
            "UPDATE transactions SET category = ?, source = ? WHERE id = ?", (category, source, tx_id)
        )
    conn.commit()
    return len(rows)
