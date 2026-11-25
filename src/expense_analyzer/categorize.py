"""Automatic category assignment.

Priority, highest first:
1. ``manual``  - a category the user picked for this transaction
2. ``learned`` - a category the user picked for the same payee before
3. ``rule``    - the first matching pattern from ``config/categories.yaml``
4. ``fallback`` - "Uncategorized" for expenses, "Other Income" for income
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml


def payee_key(payee: str) -> str:
    """Normalise a payee so "REWE Markt 1234" and "Rewe Markt 5678" match."""
    text = re.sub(r"[\d/#*.,:;_-]+", " ", payee.lower())
    return " ".join(text.split())


@dataclass
class Categorizer:
    rules: dict[str, list[re.Pattern]]
    fallback_expense: str = "Uncategorized"
    fallback_income: str = "Other Income"
    learned: dict[str, str] = field(default_factory=dict)
    # Categories left out of income/expense totals, e.g. transfers between own accounts.
    excluded: list[str] = field(default_factory=list)

    @classmethod
    def from_yaml(cls, path: Path, learned: dict[str, str] | None = None) -> "Categorizer":
        config = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
        rules = {
            name: [re.compile(pattern, re.IGNORECASE) for pattern in patterns or []]
            for name, patterns in (config.get("categories") or {}).items()
        }
        return cls(
            rules=rules,
            fallback_expense=config.get("fallback_expense", "Uncategorized"),
            fallback_income=config.get("fallback_income", "Other Income"),
            learned=learned or {},
            excluded=list(config.get("exclude_from_totals") or []),
        )

    @property
    def categories(self) -> list[str]:
        names = list(self.rules) + [self.fallback_expense, self.fallback_income, *self.excluded]
        return list(dict.fromkeys(names))

    def categorize(self, payee: str, description: str, amount: float) -> tuple[str, str]:
        """Return ``(category, source)`` for one transaction."""
        learned = self.learned.get(payee_key(payee))
        if learned:
            return learned, "learned"
        text = f"{payee} {description}"
        for name, patterns in self.rules.items():
            if any(pattern.search(text) for pattern in patterns):
                return name, "rule"
        return (self.fallback_income if amount > 0 else self.fallback_expense), "fallback"
