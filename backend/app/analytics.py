"""Dashboard aggregations (spec section 6). Everything is computed from transactions."""

from __future__ import annotations

from typing import Any

import pandas as pd
from sqlmodel import Session

from .data import Filters, add_months, category_index, load_frame, month_range

TOP_MERCHANTS = 20


def _income(frame: pd.DataFrame) -> int:
    return int(frame.loc[frame["flow"] == "income", "amount_cents"].sum()) if len(frame) else 0


def _spending(frame: pd.DataFrame) -> int:
    return int(frame["spend_cents"].sum()) if len(frame) else 0


def _rate(income: int, spending: int) -> float | None:
    return round((income - spending) / income, 4) if income > 0 else None


def dashboard(session: Session, filters: Filters) -> dict[str, Any]:
    frame = load_frame(session, filters)
    if frame.empty:
        return {
            "empty": True,
            "months": [],
            "kpis": None,
            "monthly": None,
            "categories": [],
            "sankey": {"nodes": [], "links": []},
            "month_vs_average": [],
            "merchants": [],
        }

    first_month = filters.date_from.strftime("%Y-%m") if filters.date_from else frame["month"].min()
    last_month = filters.date_to.strftime("%Y-%m") if filters.date_to else frame["month"].max()
    last_month = min(last_month, frame["month"].max())
    months = month_range(first_month, last_month)

    return {
        "empty": False,
        "months": months,
        "current_month": last_month,
        "kpis": _kpis(session, filters, last_month),
        "monthly": _monthly(frame, months),
        "categories": _category_tree(frame),
        "sankey": _sankey(frame),
        "month_vs_average": _month_vs_average(session, filters, last_month),
        "merchants": _merchants(frame, months),
        "totals": {
            "income_cents": _income(frame),
            "spending_cents": _spending(frame),
            "transactions": int(len(frame)),
        },
    }


def _kpis(session: Session, filters: Filters, month: str) -> dict[str, Any]:
    """This month vs. the average of the 12 months before it (date range ignored)."""
    history_filters = filters.model_copy(update={"date_from": None, "date_to": None})
    frame = load_frame(session, history_filters)
    current = frame[frame["month"] == month]
    previous_months = month_range(add_months(month, -12), add_months(month, -1))
    previous = frame[frame["month"].isin(previous_months)]
    months_with_data = max(1, previous["month"].nunique())

    income, spending = _income(current), _spending(current)
    avg_income = _income(previous) // months_with_data if len(previous) else None
    avg_spending = _spending(previous) // months_with_data if len(previous) else None
    avg_net = (
        (avg_income - avg_spending) if avg_income is not None and avg_spending is not None else None
    )
    return {
        "month": month,
        "income_cents": income,
        "spending_cents": spending,
        "net_cents": income - spending,
        "savings_rate": _rate(income, spending),
        "avg_income_cents": avg_income,
        "avg_spending_cents": avg_spending,
        "avg_net_cents": avg_net,
        "avg_savings_rate": _rate(avg_income or 0, avg_spending or 0) if avg_income else None,
        "avg_months": int(previous["month"].nunique()),
    }


def _monthly(frame: pd.DataFrame, months: list[str]) -> dict[str, Any]:
    expenses = frame[frame["flow"] == "expense"]
    by = expenses.groupby(["top_id", "top_name", "color", "month"])["spend_cents"].sum()
    totals = expenses.groupby(["top_id", "top_name", "color"])["spend_cents"].sum()
    series = []
    for (top_id, top_name, color), total in totals.sort_values(ascending=False).items():
        values = [int(by.get((top_id, top_name, color, m), 0)) for m in months]
        series.append(
            {
                "id": int(top_id),
                "name": top_name,
                "color": color,
                "total_cents": int(total),
                "values": values,
            }
        )
    income = frame[frame["flow"] == "income"].groupby("month")["amount_cents"].sum()
    return {
        "months": months,
        "series": series,
        "income": [int(income.get(m, 0)) for m in months],
        "spending": [int(expenses[expenses["month"] == m]["spend_cents"].sum()) for m in months],
    }


def _category_tree(frame: pd.DataFrame) -> list[dict[str, Any]]:
    expenses = frame[frame["flow"] == "expense"]
    tree = []
    for (top_id, top_name, color), group in expenses.groupby(["top_id", "top_name", "color"]):
        total = int(group["spend_cents"].sum())
        if total <= 0:
            continue
        children: list[dict[str, Any]] = []
        for (cid, path), sub in group.groupby(["category_id", "category"], dropna=False):
            value = int(sub["spend_cents"].sum())
            if value > 0:
                name = str(path).split(" > ")[-1] if " > " in str(path) else "(general)"
                children.append(
                    {
                        "id": None if pd.isna(cid) else int(cid),
                        "name": name,
                        "value": value,
                        "count": int(len(sub)),
                    }
                )
        children.sort(key=lambda c: -c["value"])
        tree.append(
            {
                "id": int(top_id),
                "name": top_name,
                "color": color,
                "value": total,
                "count": int(len(group)),
                "children": children,
            }
        )
    tree.sort(key=lambda c: -c["value"])
    return tree


def _sankey(frame: pd.DataFrame) -> dict[str, Any]:
    """Income sources -> Income -> Needs / Wants -> categories, plus Income -> Savings."""
    nodes: dict[str, dict[str, Any]] = {}
    links: list[dict[str, Any]] = []

    def node(name: str, color: str | None = None, **extra: Any) -> str:
        if name not in nodes:
            nodes[name] = {
                "name": name,
                **({"itemStyle": {"color": color}} if color else {}),
                **extra,
            }
        return name

    income = frame[frame["flow"] == "income"]
    expenses = frame[frame["flow"] == "expense"]
    income_total = int(income["amount_cents"].sum())
    spend_total = int(expenses["spend_cents"].sum())
    node("Income", "#10b981")
    for path, value in (
        income.groupby("category")["amount_cents"].sum().sort_values(ascending=False).items()
    ):
        if value > 0:
            label = str(path).split(" > ")[-1]
            label = "Other income" if label in ("Uncategorized", "Income") else label
            source = node(f"{label} ", "#34d399", kind="income")
            links.append({"source": source, "target": "Income", "value": int(value)})
    deficit = max(0, spend_total - income_total)
    if deficit:
        node("From savings", "#f59e0b")
        links.append({"source": "From savings", "target": "Income", "value": deficit})
    for label, essential, color in (("Needs", True, "#6366f1"), ("Wants", False, "#ec4899")):
        part = expenses[expenses["is_essential"] == essential]
        part_total = int(part["spend_cents"].sum())
        if part_total <= 0:
            continue
        node(label, color)
        links.append({"source": "Income", "target": label, "value": part_total})
        for (top_id, top_name, cat_color), value in (
            part.groupby(["top_id", "top_name", "color"])["spend_cents"]
            .sum()
            .sort_values(ascending=False)
            .items()
        ):
            if value > 0:
                target = node(top_name, cat_color, category_id=int(top_id))
                links.append({"source": label, "target": target, "value": int(value)})
    savings = income_total - spend_total
    if savings > 0:
        node("Savings", "#22c55e")
        links.append({"source": "Income", "target": "Savings", "value": savings})
    return {"nodes": list(nodes.values()), "links": links}


def _month_vs_average(session: Session, filters: Filters, month: str) -> list[dict[str, Any]]:
    history_filters = filters.model_copy(update={"date_from": None, "date_to": None})
    frame = load_frame(session, history_filters)
    expenses = frame[frame["flow"] == "expense"]
    previous_months = month_range(add_months(month, -6), add_months(month, -1))
    months_with_data = frame[frame["month"].isin(previous_months)]["month"].nunique()
    if months_with_data == 0:
        return []
    current = (
        expenses[expenses["month"] == month]
        .groupby(["top_id", "top_name", "color"])["spend_cents"]
        .sum()
    )
    previous = (
        expenses[expenses["month"].isin(previous_months)]
        .groupby(["top_id", "top_name", "color"])["spend_cents"]
        .sum()
        / months_with_data
    )
    keys = set(current.index) | set(previous.index)
    rows = []
    for key in keys:
        cur = int(current.get(key, 0))
        avg = int(round(float(previous.get(key, 0))))
        if cur == 0 and avg == 0:
            continue
        rows.append(
            {
                "id": int(key[0]),
                "name": key[1],
                "color": key[2],
                "current_cents": cur,
                "average_cents": avg,
                "diff_cents": cur - avg,
                "diff_ratio": round((cur - avg) / avg, 3) if avg else None,
            }
        )
    rows.sort(key=lambda r: r["diff_cents"])
    return rows


def _merchants(frame: pd.DataFrame, months: list[str]) -> list[dict[str, Any]]:
    expenses = frame[(frame["flow"] == "expense") & (frame["merchant"] != "")]
    if expenses.empty:
        return []
    totals = expenses.groupby("merchant")["spend_cents"].sum().sort_values(ascending=False)
    by_month = expenses.groupby(["merchant", "month"])["spend_cents"].sum()
    result = []
    for merchant, total in totals.head(TOP_MERCHANTS).items():
        group = expenses[expenses["merchant"] == merchant]
        top = group.groupby(["top_name", "color"])["spend_cents"].sum().idxmax()
        count = int(len(group))
        result.append(
            {
                "merchant": merchant,
                "total_cents": int(total),
                "count": count,
                "average_cents": int(total) // count if count else 0,
                "category": top[0],
                "color": top[1],
                "last_date": group["booked_on"].max().date().isoformat(),
                "sparkline": [int(by_month.get((merchant, m), 0)) for m in months],
            }
        )
    return result


def category_options(session: Session) -> list[dict[str, Any]]:
    return [
        {
            "id": c.id,
            "name": c.name,
            "path": c.path,
            "top_id": c.top_id,
            "color": c.color,
            "kind": c.kind,
        }
        for c in sorted(category_index(session).values(), key=lambda c: c.path)
    ]
