"""Fingerprints that make re-importing overlapping exports safe."""

from __future__ import annotations

import hashlib
from collections import Counter
from collections.abc import Sequence

from .profiles import ParsedRow


def _base(account_id: int, row: ParsedRow) -> str:
    return "|".join(
        [
            str(account_id),
            row.booked_on.isoformat(),
            str(row.amount_cents),
            row.merchant_normalized,
            row.reference.strip(),
        ]
    )


def fingerprints(account_id: int, rows: Sequence[ParsedRow]) -> list[str]:
    """SHA-256 of account + date + amount + merchant + reference.

    When the file itself has truly identical rows (two coffees, same day, same price),
    each repeat gets a per-file sequence number so all of them are kept. The first
    occurrence has no suffix, so it matches the same row from an overlapping export.
    """
    seen: Counter[str] = Counter()
    result = []
    for row in rows:
        base = _base(account_id, row)
        seq = seen[base]
        seen[base] += 1
        key = base if seq == 0 else f"{base}|#{seq}"
        result.append(hashlib.sha256(key.encode("utf-8")).hexdigest())
    return result
