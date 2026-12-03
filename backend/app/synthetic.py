"""Synthetic transaction generator for performance tests and demos.

``uv run python -m app.synthetic --rows 20000 --years 5`` fills the configured
database (use ``COST_ANALYZER_DATA_DIR`` to point at a throwaway folder).
"""

from __future__ import annotations

import argparse
import hashlib
import random
from datetime import date, timedelta

from sqlmodel import Session, select

from .categorize.engine import Categorizer, Item
from .importers.normalize import normalize_merchant
from .models import Account, ImportBatch, Transaction

FIXED = [  # day, cents, merchant, yearly increase
    (1, 345000, "ACME OY PALKKA", 0.02),
    (2, -98000, "AS OY KOIVUKUJA VUOKRA", 0.03),
    (3, -3990, "ELISA OYJ", 0.05),
    (5, -1599, "NETFLIX.COM", 0.08),
    (6, -1099, "SPOTIFY", 0.05),
    (7, -999, "DISNEY PLUS", 0.0),
    (8, -2450, "LÄHITAPIOLA", 0.04),
    (12, -6500, "HELEN OY", 0.12),
    (20, -690, "PALVELUMAKSUT", 0.0),
    (22, -4900, "ELIXIA", 0.0),
]
VARIABLE = [  # merchant, min, max, weight
    ("K-MARKET KAMPPI", 500, 6500, 18),
    ("PRISMA ITIS", 2500, 12000, 8),
    ("LIDL", 1000, 5000, 8),
    ("S-MARKET KALLIO", 800, 6000, 8),
    ("WOLT", 1800, 4500, 7),
    ("FOODORA", 1800, 4000, 3),
    ("HSL", 290, 300, 10),
    ("NESTE", 4500, 8000, 3),
    ("ROBERTS COFFEE", 380, 650, 12),
    ("RAVINTOLA SEA HORSE", 3500, 9000, 2),
    ("ALKO", 1500, 4000, 2),
    ("YLIOPISTON APTEEKKI", 800, 3000, 2),
    ("ZALANDO", 3000, 12000, 2),
    ("VERKKOKAUPPA.COM", 2000, 25000, 1),
    ("TOKMANNI", 800, 4000, 2),
    ("FINNKINO", 1300, 3000, 1),
    ("IKEA", 2000, 30000, 1),
    ("MUSTI JA MIRRI", 2000, 6000, 1),
    ("UNKNOWN SHOP", 500, 5000, 2),
]
# Average variable (non-fixed) spending per month, in cents. Amounts are scaled so
# the total stays realistic regardless of how many rows are requested.
VARIABLE_BUDGET_CENTS = 175000


def generate(
    session: Session, rows: int = 20000, years: int = 5, seed: int = 1, end: date | None = None
) -> int:
    rnd = random.Random(seed)
    end = end or date.today().replace(day=1) - timedelta(days=1)
    start = date(end.year - years, end.month, 1) + timedelta(days=32)
    start = start.replace(day=1)
    account = session.exec(select(Account).where(Account.name == "Synthetic")).first()
    if account is None:
        account = Account(name="Synthetic", type="checking")
        session.add(account)
        session.flush()
    batch = ImportBatch(
        account_id=account.id or 0,
        filename="synthetic.csv",
        file_sha256=f"synthetic-{seed}",
        rows_total=0,
    )
    session.add(batch)
    session.flush()
    engine = Categorizer.from_session(session)
    months = []
    cursor = start
    while cursor <= end:
        months.append(cursor)
        cursor = (cursor + timedelta(days=32)).replace(day=1)
    fixed_count = len(FIXED) * len(months)
    per_month = max(1, (rows - fixed_count) // max(1, len(months)))
    weights = [v[3] for v in VARIABLE]
    mean_draw = sum((v[1] + v[2]) / 2 * v[3] for v in VARIABLE) / sum(weights)
    scale = min(1.0, VARIABLE_BUDGET_CENTS / (per_month * mean_draw))
    created = 0
    for index, month in enumerate(months):
        growth = index / 12
        entries = []
        for day, cents, merchant, increase in FIXED:
            entries.append(
                (month.replace(day=day), int(cents * (1 + increase) ** growth), merchant)
            )
        for _ in range(per_month):
            merchant, lo, hi, _w = rnd.choices(VARIABLE, weights)[0]
            day = rnd.randint(1, 28)
            cents = max(50, int(rnd.randint(lo, hi) * scale))
            entries.append((month.replace(day=day), -cents, merchant))
        for seq, (booked_on, cents, merchant) in enumerate(entries):
            normalized = normalize_merchant(merchant)
            result = engine.categorize(Item(normalized, merchant, "", cents))
            fp = hashlib.sha256(f"syn|{seed}|{booked_on}|{cents}|{merchant}|{seq}".encode())
            session.add(
                Transaction(
                    account_id=account.id or 0,
                    batch_id=batch.id or 0,
                    fingerprint=fp.hexdigest(),
                    booked_on=booked_on,
                    amount_cents=cents,
                    counterparty_raw=merchant,
                    merchant_normalized=normalized,
                    category_id=result.category_id,
                    category_source=result.source,
                    confidence=result.confidence,
                    category_detail=result.detail,
                    is_transfer=result.is_transfer,
                )
            )
            created += 1
    batch.rows_total = batch.rows_new = created
    session.add(batch)
    engine.hits.clear()
    session.commit()
    return created


def main() -> None:
    from .db import get_engine, init_db

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rows", type=int, default=20000)
    parser.add_argument("--years", type=int, default=5)
    args = parser.parse_args()
    init_db()
    with Session(get_engine()) as session:
        print(f"Created {generate(session, args.rows, args.years)} transactions")


if __name__ == "__main__":
    main()
