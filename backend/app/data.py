"""Shared filter model and transaction loading for analytics and savings."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import pandas as pd
from pydantic import BaseModel
from sqlmodel import Session, col, select

from .models import Category, Transaction


class Filters(BaseModel):
    date_from: date | None = None
    date_to: date | None = None
    account_ids: list[int] = []
    include_categories: list[int] = []  # top-level ids
    exclude_categories: list[int] = []  # top-level ids
    essential: str = "all"  # all | essential | discretionary


@dataclass
class CategoryInfo:
    id: int
    name: str
    path: str
    top_id: int
    top_name: str
    kind: str
    color: str
    is_essential: bool
    budget_cents: int | None


def category_index(session: Session) -> dict[int, CategoryInfo]:
    cats = {c.id: c for c in session.exec(select(Category)).all() if c.id is not None}
    index = {}
    for cid, c in cats.items():
        top = cats.get(c.parent_id, c) if c.parent_id is not None else c
        assert top.id is not None
        index[cid] = CategoryInfo(
            id=cid,
            name=c.name,
            path=c.name if top.id == cid else f"{top.name} > {c.name}",
            top_id=top.id,
            top_name=top.name,
            kind=top.kind,
            color=top.color,
            is_essential=c.is_essential,
            budget_cents=c.monthly_budget_cents,
        )
    return index


UNCATEGORIZED_COLOR = "#a1a1aa"
FRAME_COLUMNS = [
    "id",
    "booked_on",
    "month",
    "amount_cents",
    "merchant",
    "account_id",
    "category_id",
    "category",
    "top_id",
    "top_name",
    "color",
    "kind",
    "is_essential",
    "flow",
    "spend_cents",
]


def load_frame(
    session: Session, filters: Filters | None = None, *, analysis_only: bool = True
) -> pd.DataFrame:
    """Transactions as a DataFrame with category info.

    ``flow`` is ``income`` for income categories (and uncategorized money in), else
    ``expense``. ``spend_cents`` is positive spending (refunds reduce it). With
    ``analysis_only`` transfers and excluded rows are dropped: they never count.
    """
    filters = filters or Filters()
    query = select(  # type: ignore[call-overload]
        Transaction.id,
        Transaction.booked_on,
        Transaction.amount_cents,
        Transaction.merchant_normalized,
        Transaction.account_id,
        Transaction.category_id,
        Transaction.is_transfer,
        Transaction.is_excluded,
    )
    if analysis_only:
        query = query.where(
            col(Transaction.is_transfer).is_(False), col(Transaction.is_excluded).is_(False)
        )
    if filters.date_from:
        query = query.where(Transaction.booked_on >= filters.date_from)
    if filters.date_to:
        query = query.where(Transaction.booked_on <= filters.date_to)
    if filters.account_ids:
        query = query.where(col(Transaction.account_id).in_(filters.account_ids))
    rows = session.exec(query).all()
    cats = category_index(session)
    records = []
    for tid, booked_on, amount, merchant, account_id, category_id, _t, _e in rows:
        info = cats.get(category_id) if category_id is not None else None
        if info is not None and info.kind == "transfer":
            continue
        flow = (
            "income"
            if (info and info.kind == "income") or (info is None and amount > 0)
            else "expense"
        )
        if filters.include_categories and (
            info is None or info.top_id not in filters.include_categories
        ):
            continue
        if (
            filters.exclude_categories
            and info is not None
            and info.top_id in filters.exclude_categories
        ):
            continue
        if filters.essential != "all" and flow == "expense":
            essential = bool(info and info.is_essential)
            if (filters.essential == "essential") != essential:
                continue
        records.append(
            (
                tid,
                booked_on,
                booked_on.strftime("%Y-%m"),
                amount,
                merchant,
                account_id,
                category_id,
                info.path if info else "Uncategorized",
                info.top_id if info else 0,
                info.top_name if info else "Uncategorized",
                info.color if info else UNCATEGORIZED_COLOR,
                info.kind if info else "expense",
                bool(info and info.is_essential),
                flow,
                -amount if flow == "expense" else 0,
            )
        )
    frame = pd.DataFrame.from_records(records, columns=FRAME_COLUMNS)
    if not frame.empty:
        frame["booked_on"] = pd.to_datetime(frame["booked_on"])
    return frame


def month_range(start: str, end: str) -> list[str]:
    """Inclusive list of ``YYYY-MM`` strings."""
    if start > end:
        return []
    return [p.strftime("%Y-%m") for p in pd.period_range(start, end, freq="M")]


def add_months(month: str, delta: int) -> str:
    return (pd.Period(month, freq="M") + delta).strftime("%Y-%m")
