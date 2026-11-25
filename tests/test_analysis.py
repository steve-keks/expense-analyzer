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
    assert analysis.month_summary(frame(), "2026-10") == {"income": 3000.0, "expenses": 30.0, "net": 2970.0}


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
