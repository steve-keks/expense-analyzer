"""Recurring-series (subscription) detection."""

from __future__ import annotations

import statistics
from collections import defaultdict
from collections.abc import Iterable
from datetime import date, timedelta

from .types import Series, Tx

# name -> (min gap days, max gap days, nominal days, minimum number of charges)
PERIODS = {
    "monthly": (28, 31, 30, 3),
    "quarterly": (89, 92, 91, 3),
    "yearly": (365, 366, 365, 2),
}


def _amount_steps(amounts: list[int], tolerance: float) -> int:
    """How many times the amount moved by more than the tolerance between charges."""
    steps = 0
    for previous, current in zip(amounts, amounts[1:], strict=False):
        if previous and abs(current - previous) / previous > tolerance:
            steps += 1
    return steps


def detect_series(
    txs: Iterable[Tx],
    as_of: date,
    amount_tolerance: float = 0.10,
    day_tolerance: int = 3,
) -> list[Series]:
    """Find merchants charged at a regular interval with a stable amount.

    Gaps between consecutive charges must fit one period (with ``day_tolerance``),
    and amounts must stay within ``amount_tolerance`` of the previous charge, except
    for at most one step (a price change).
    """
    by_merchant: dict[str, list[Tx]] = defaultdict(list)
    for tx in txs:
        if tx.amount_cents < 0 and tx.merchant:
            by_merchant[tx.merchant].append(tx)
    found: list[Series] = []
    for merchant, charges in by_merchant.items():
        charges.sort(key=lambda t: (t.booked_on, t.id))
        if len(charges) < 2:
            continue
        gaps = [
            (b.booked_on - a.booked_on).days for a, b in zip(charges, charges[1:], strict=False)
        ]
        amounts = [t.spend for t in charges]
        for name, (lo, hi, nominal, minimum) in PERIODS.items():
            if len(charges) < minimum:
                continue
            fitting = sum(lo - day_tolerance <= g <= hi + day_tolerance for g in gaps)
            if fitting / len(gaps) < 0.8:
                continue
            if _amount_steps(amounts, amount_tolerance) > max(1, len(amounts) // 6):
                continue
            last = charges[-1].booked_on
            next_expected = last + timedelta(days=nominal)
            active = (as_of - last).days <= hi + max(day_tolerance, nominal // 2)
            categories: defaultdict[tuple[str, str], int] = defaultdict(int)
            for t in charges:
                categories[(t.top_category, t.category)] += 1
            top_category, category = max(categories.items(), key=lambda kv: kv[1])[0]
            found.append(
                Series(
                    merchant=merchant,
                    period=name,
                    period_days=nominal,
                    top_category=top_category,
                    category=category,
                    tx_ids=[t.id for t in charges],
                    dates=[t.booked_on for t in charges],
                    amounts=amounts,
                    active=active,
                    next_expected=next_expected,
                )
            )
            break
    found.sort(key=lambda s: -s.yearly_cents)
    return found


def typical_amount(series: Series) -> int:
    return int(statistics.median(series.amounts))
