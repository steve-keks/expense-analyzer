"""Plain data types for the savings rules (kept free of database code for testing)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any


@dataclass(frozen=True)
class Tx:
    id: int
    booked_on: date
    amount_cents: int  # negative = expense
    merchant: str
    top_category: str  # "Uncategorized" when none
    category: str  # subcategory name or top-level name
    is_essential: bool = False

    @property
    def month(self) -> str:
        return self.booked_on.strftime("%Y-%m")

    @property
    def spend(self) -> int:
        return -self.amount_cents


@dataclass
class Context:
    as_of: date
    months: list[str]  # analysis window months (YYYY-MM), oldest first
    prefs: dict[str, Any]
    budgets: dict[str, int] = field(default_factory=dict)  # category name/path -> cents/month
    essential: dict[str, bool] = field(default_factory=dict)  # top-level name -> essential
    subscription_marks: dict[str, str] = field(default_factory=dict)  # merchant -> keep|review

    def cut_willingness(self, top_category: str) -> float:
        overrides = self.prefs.get("cut_willingness_overrides") or {}
        if top_category in overrides:
            return float(overrides[top_category])
        if self.essential.get(top_category, False):
            return float(self.prefs.get("cut_willingness_essential", 0.0))
        return float(self.prefs.get("cut_willingness_discretionary", 0.25))


@dataclass
class Finding:
    key: str
    rule: str
    title: str
    reason: str
    formula: str
    yearly_cents: int
    tx_ids: list[int]
    category: str | None = None
    merchant: str | None = None
    scope: dict[str, Any] = field(default_factory=dict)
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def monthly_cents(self) -> int:
        return round(self.yearly_cents / 12)


@dataclass
class Series:
    """A detected recurring payment (subscription, bill)."""

    merchant: str
    period: str  # monthly | quarterly | yearly
    period_days: int
    top_category: str
    category: str
    tx_ids: list[int]
    dates: list[date]
    amounts: list[int]  # positive cents, oldest first
    active: bool
    next_expected: date

    @property
    def per_year(self) -> int:
        return {"monthly": 12, "quarterly": 4, "yearly": 1}[self.period]

    @property
    def last_amount(self) -> int:
        return self.amounts[-1]

    @property
    def first_amount(self) -> int:
        return self.amounts[0]

    @property
    def yearly_cents(self) -> int:
        return self.last_amount * self.per_year

    @property
    def price_increase_cents(self) -> int:
        return max(0, self.last_amount - self.first_amount)
