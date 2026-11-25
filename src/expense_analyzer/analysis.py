"""Monthly and yearly aggregations used by the dashboard."""

from __future__ import annotations

import pandas as pd


def with_month(df: pd.DataFrame) -> pd.DataFrame:
    return df.assign(month=df["date"].dt.to_period("M").astype(str))


def month_summary(df: pd.DataFrame, month: str | None) -> dict[str, float]:
    """Income and expenses for one month (or all months with ``None``).

    Refunds reduce expenses, not add income. Also returns the two ratios the
    dashboard shows: expenses / income and net / income (savings rate).
    """
    spending = df["category"].isin(spending_categories(df))
    rows = with_month(df).assign(spending=spending)
    if month:
        rows = rows[rows["month"] == month]
    income = rows.loc[~rows["spending"], "amount"].sum()
    expenses = -rows.loc[rows["spending"], "amount"].sum()
    return {
        "income": income,
        "expenses": expenses,
        "net": income - expenses,
        "expense_ratio": expenses / income if income > 0 else 0.0,
        "savings_rate": (income - expenses) / income if income > 0 else 0.0,
    }


def monthly_series(df: pd.DataFrame) -> pd.DataFrame:
    """Income, expenses and net (cash flow) for every month from first to last, gaps as 0."""
    spending = df["category"].isin(spending_categories(df))
    rows = with_month(df).assign(spending=spending)
    income = rows[~rows["spending"]].groupby("month")["amount"].sum()
    expenses = -rows[rows["spending"]].groupby("month")["amount"].sum()
    periods = pd.period_range(rows["month"].min(), rows["month"].max(), freq="M").astype(str)
    table = pd.DataFrame({"income": income, "expenses": expenses}).reindex(periods).fillna(0.0)
    table["net"] = table["income"] - table["expenses"]
    return table


def forecast(values: pd.Series, horizon: int = 3, window: int = 6,
             floor: float | None = 0.0) -> pd.DataFrame:
    """Naive forecast for the months after ``values`` (indexed by "YYYY-MM").

    The forecast is the average of the last ``window`` months; the bounds are that
    average plus/minus their standard deviation (at least 10% of the average, so a
    flat history still shows its uncertainty). ``floor`` clips the lower bound,
    e.g. at 0 for income and expenses; pass ``None`` for cash flow.
    """
    recent = values.iloc[-window:]
    mean = recent.mean()
    spread = max(recent.std(ddof=0) if len(recent) > 1 else 0.0, abs(mean) * 0.1)
    last = pd.Period(values.index[-1], freq="M")
    months = [str(last + step) for step in range(1, horizon + 1)]
    lower = mean - spread if floor is None else max(mean - spread, floor)
    return pd.DataFrame({"forecast": mean, "lower": lower, "upper": mean + spread}, index=months)


def group_other(values: pd.Series, keep: list[str]) -> pd.Series:
    """Values for the ``keep`` categories (in that order), the rest summed into "Other".

    Using a fixed ``keep`` list (e.g. the all-time top five) means a category keeps its
    color in every period instead of being promoted or folded month by month.
    """
    kept = values.reindex([name for name in keep if name in values.index])
    rest = values.drop(kept.index).sum()
    return pd.concat([kept, pd.Series({"Other": rest})]) if rest > 0 else kept


def income_by_category(df: pd.DataFrame, month: str | None = None) -> pd.Series:
    """Income per category (categories that are mostly incoming money), largest first."""
    rows = with_month(df)
    income_rows = rows[~rows["category"].isin(spending_categories(df))]
    if month:
        income_rows = income_rows[income_rows["month"] == month]
    totals = income_rows.groupby("category")["amount"].sum()
    return totals[totals > 0].sort_values(ascending=False)


def budget_compliance(df: pd.DataFrame, budgets: dict[str, float],
                      month: str | None = None) -> pd.DataFrame:
    """Budget vs. actual spending per budgeted category.

    For one month the budget is the monthly budget; for all months (``None``) it
    is the monthly budget times the number of months in the data.
    """
    if not budgets:
        return pd.DataFrame(columns=["budget", "spent", "used"])
    months = 1 if month else with_month(df)["month"].nunique()
    spent = expenses_by_category(df, month)
    table = pd.DataFrame({"budget": pd.Series(budgets) * months})
    table["spent"] = spent.reindex(table.index).fillna(0.0)
    table["used"] = table["spent"] / table["budget"]
    return table.sort_values("budget", ascending=False)


def expenses_by_category(df: pd.DataFrame, month: str | None = None) -> pd.Series:
    """Net spending per category (refunds reduce their category), largest first."""
    rows = with_month(df)
    if month:
        rows = rows[rows["month"] == month]
    spending = rows[rows["category"].isin(spending_categories(rows))]
    totals = -spending.groupby("category")["amount"].sum()
    return totals[totals > 0].sort_values(ascending=False)


def spending_categories(df: pd.DataFrame) -> list[str]:
    """Categories that are mostly outgoing money."""
    net = df.groupby("category")["amount"].sum()
    return list(net[net < 0].index)


def monthly_by_category(df: pd.DataFrame, top: list[str]) -> pd.DataFrame:
    """Monthly spending with categories outside ``top`` folded into "Other"."""
    rows = with_month(df)
    rows = rows[rows["category"].isin(spending_categories(rows))]
    rows = rows.assign(group=rows["category"].where(rows["category"].isin(top), "Other"))
    table = (-rows.groupby(["month", "group"])["amount"].sum()).clip(lower=0).unstack(fill_value=0)
    return table[[c for c in [*top, "Other"] if c in table.columns]]


def years(df: pd.DataFrame) -> list[int]:
    """Years with transactions, newest first."""
    return sorted(df["date"].dt.year.unique().tolist(), reverse=True)


def _year_rows(df: pd.DataFrame, year: int) -> pd.DataFrame:
    """One year's rows, flagged as spending using the whole history (like ``month_summary``)."""
    spending = df["category"].isin(spending_categories(df))
    rows = df.assign(spending=spending, month_number=df["date"].dt.month)
    return rows[rows["date"].dt.year == year]


def monthly_totals(df: pd.DataFrame, year: int) -> pd.DataFrame:
    """Income, expenses and net for each month 1-12 of ``year`` (zero where no data)."""
    rows = _year_rows(df, year)
    income = rows[~rows["spending"]].groupby("month_number")["amount"].sum()
    expenses = -rows[rows["spending"]].groupby("month_number")["amount"].sum()
    table = pd.DataFrame({"income": income, "expenses": expenses}).reindex(range(1, 13), fill_value=0.0)
    table = table.fillna(0.0)
    table["net"] = table["income"] - table["expenses"]
    table["has_data"] = table.index.isin(rows["month_number"])
    return table


def year_summary(df: pd.DataFrame, year: int) -> dict[str, float]:
    """Totals for a year, plus averages over the months that have data."""
    months = monthly_totals(df, year)
    income, expenses = months["income"].sum(), months["expenses"].sum()
    months_with_data = int(months["has_data"].sum())
    return {
        "income": income,
        "expenses": expenses,
        "net": income - expenses,
        "savings_rate": (income - expenses) / income if income > 0 else 0.0,
        "months": months_with_data,
        "avg_monthly_expenses": expenses / months_with_data if months_with_data else 0.0,
    }


def category_by_month(df: pd.DataFrame, year: int) -> pd.DataFrame:
    """Spending per category (rows) and month 1-12 (columns), plus a total, largest first.

    Refunds reduce their category; categories that net to zero or less are left out.
    """
    rows = _year_rows(df, year)
    rows = rows[rows["spending"]]
    table = (-rows.pivot_table(index="category", columns="month_number", values="amount",
                               aggfunc="sum", fill_value=0.0))
    table = table.reindex(columns=range(1, 13), fill_value=0.0)
    table["total"] = table.sum(axis=1)
    return table[table["total"] > 0].sort_values("total", ascending=False)
