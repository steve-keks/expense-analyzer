import pandas as pd

from expense_analyzer import analysis


def frame():
    return pd.DataFrame(
        {
            "date": pd.to_datetime(["2026-10-01", "2026-10-05", "2026-10-06", "2026-11-02", "2026-11-03"]),
            "amount": [3000.0, -50.0, 20.0, -80.0, -10.0],
            "category": ["Income", "Shopping", "Shopping", "Groceries", "Cash"],
        }
    )


def test_month_summary():
    # The 20 € Shopping refund lowers expenses instead of counting as income.
    summary = analysis.month_summary(frame(), "2026-10")
    assert (summary["income"], summary["expenses"], summary["net"]) == (3000.0, 30.0, 2970.0)


def test_month_summary_all_months_and_ratios():
    summary = analysis.month_summary(frame(), None)
    assert summary["income"] == 3000.0
    assert summary["expenses"] == 120.0
    assert summary["expense_ratio"] == 0.04
    assert summary["savings_rate"] == 0.96


def test_monthly_series_fills_gaps():
    df = frame()
    df.loc[4, "date"] = pd.Timestamp("2027-01-03")  # leaves Dec 2026 empty
    table = analysis.monthly_series(df)
    assert list(table.index) == ["2026-10", "2026-11", "2026-12", "2027-01"]
    assert table.loc["2026-12"].tolist() == [0.0, 0.0, 0.0]
    assert table.loc["2026-10", "net"] == 2970.0


def test_forecast_average_with_bounds():
    values = pd.Series([100.0, 200.0, 300.0], index=["2026-01", "2026-02", "2026-03"])
    result = analysis.forecast(values, horizon=2)
    assert list(result.index) == ["2026-04", "2026-05"]
    assert result["forecast"].tolist() == [200.0, 200.0]
    spread = values.std(ddof=0)
    assert result.loc["2026-04", "lower"] == 200.0 - spread
    assert result.loc["2026-04", "upper"] == 200.0 + spread


def test_forecast_flat_history_still_has_bounds_and_floor():
    flat = analysis.forecast(pd.Series([50.0], index=["2026-01"]))
    assert flat.loc["2026-02", ["lower", "upper"]].tolist() == [45.0, 55.0]
    negative = pd.Series([-100.0, 100.0], index=["2026-01", "2026-02"])
    assert analysis.forecast(negative)["lower"].iloc[0] == 0.0
    assert analysis.forecast(negative, floor=None)["lower"].iloc[0] == -100.0


def test_group_other_keeps_fixed_categories():
    values = pd.Series({"a": 1.0, "b": 5.0, "c": 3.0, "d": 2.0})
    # "a" stays separate even though it's the smallest this period; "x" has no data.
    grouped = analysis.group_other(values, keep=["a", "b", "x"])
    assert grouped.to_dict() == {"a": 1.0, "b": 5.0, "Other": 5.0}
    assert analysis.group_other(values, keep=list("abcd")).to_dict() == values.to_dict()


def test_income_by_category():
    assert analysis.income_by_category(frame()).to_dict() == {"Income": 3000.0}
    assert analysis.income_by_category(frame(), "2026-11").empty


def test_budget_compliance():
    budgets = {"Groceries": 100.0, "Shopping": 20.0}
    month = analysis.budget_compliance(frame(), budgets, "2026-11")
    assert month.loc["Groceries"].tolist() == [100.0, 80.0, 0.8]
    assert month.loc["Shopping", "spent"] == 0.0
    # All months: two months of data, so twice the monthly budget.
    total = analysis.budget_compliance(frame(), budgets)
    assert total.loc["Shopping"].tolist() == [40.0, 30.0, 0.75]
    assert analysis.budget_compliance(frame(), {}).empty


def test_refunds_reduce_their_category():
    totals = analysis.expenses_by_category(frame(), "2026-10")
    assert totals.to_dict() == {"Shopping": 30.0}


def test_years():
    df = frame()
    df.loc[0, "date"] = pd.Timestamp("2025-12-31")
    assert analysis.years(df) == [2026, 2025]


def test_monthly_totals_has_all_twelve_months():
    table = analysis.monthly_totals(frame(), 2026)
    assert list(table.index) == list(range(1, 13))
    assert table.loc[10, ["income", "expenses", "net"]].tolist() == [3000.0, 30.0, 2970.0]
    assert table.loc[11, ["income", "expenses"]].tolist() == [0.0, 90.0]
    assert table.loc[1, "expenses"] == 0.0
    assert table["has_data"].sum() == 2


def test_year_summary():
    summary = analysis.year_summary(frame(), 2026)
    assert summary["income"] == 3000.0
    assert summary["expenses"] == 120.0
    assert summary["net"] == 2880.0
    assert summary["savings_rate"] == 0.96
    # Averaged over the 2 months with data, not all 12.
    assert summary["months"] == 2
    assert summary["avg_monthly_expenses"] == 60.0


def test_category_by_month():
    table = analysis.category_by_month(frame(), 2026)
    assert list(table.index) == ["Groceries", "Shopping", "Cash"]
    assert table.loc["Shopping", 10] == 30.0
    assert table.loc["Groceries", 11] == 80.0
    assert table.loc["Groceries", "total"] == 80.0
    assert "Income" not in table.index


def test_monthly_by_category_folds_other():
    table = analysis.monthly_by_category(frame(), top=["Groceries"])
    assert list(table.columns) == ["Groceries", "Other"]
    assert table.loc["2026-11", "Other"] == 10.0
    assert table.loc["2026-10", "Other"] == 30.0
