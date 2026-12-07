from __future__ import annotations

import time
from datetime import date

from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlmodel import Session

from app.synthetic import generate
from tests.conftest import import_file

SPEND_SQL = """
SELECT COALESCE(SUM(-t.amount_cents), 0) FROM transactions t
LEFT JOIN categories c ON c.id = t.category_id
LEFT JOIN categories p ON p.id = c.parent_id
WHERE t.is_transfer = 0 AND t.is_excluded = 0
  AND COALESCE(p.kind, c.kind, CASE WHEN t.amount_cents > 0 THEN 'income' ELSE 'expense' END)
      = 'expense'
  AND t.booked_on BETWEEN :start AND :end
"""
INCOME_SQL = """
SELECT COALESCE(SUM(t.amount_cents), 0) FROM transactions t
LEFT JOIN categories c ON c.id = t.category_id
LEFT JOIN categories p ON p.id = c.parent_id
WHERE t.is_transfer = 0 AND t.is_excluded = 0
  AND COALESCE(p.kind, c.kind, CASE WHEN t.amount_cents > 0 THEN 'income' ELSE 'expense' END)
      = 'income'
  AND t.booked_on BETWEEN :start AND :end
"""


def sql_sum(session: Session, query: str, start: date, end: date) -> int:
    return int(session.execute(text(query), {"start": start, "end": end}).scalar_one())


def test_dashboard_totals_match_sql(client: TestClient, session: Session) -> None:
    import_file(client, "fi_op_2026_09.csv", "Checking")
    import_file(client, "fi_op_2026_10.csv", "Checking")
    import_file(client, "credit_card.csv", "Card", invert=True)
    start, end = date(2026, 9, 1), date(2026, 10, 31)
    dash = client.post(
        "/api/analytics/dashboard", json={"date_from": str(start), "date_to": str(end)}
    ).json()
    assert dash["totals"]["spending_cents"] == sql_sum(session, SPEND_SQL, start, end)
    assert dash["totals"]["income_cents"] == sql_sum(session, INCOME_SQL, start, end)
    assert (
        sum(sum(s["values"]) for s in dash["monthly"]["series"]) == dash["totals"]["spending_cents"]
    )
    assert sum(c["value"] for c in dash["categories"]) == dash["totals"]["spending_cents"]
    # KPI strip for the latest month matches the monthly bars.
    kpis = dash["kpis"]
    assert kpis["month"] == "2026-10"
    assert kpis["spending_cents"] == dash["monthly"]["spending"][-1]
    assert kpis["income_cents"] == dash["monthly"]["income"][-1]
    assert kpis["avg_months"] == 1


def test_excluded_transactions_do_not_count(client: TestClient, session: Session) -> None:
    import_file(client, "intl_generic.csv", "Checking")
    rows = client.post("/api/transactions/search", json={"q": "RENT"}).json()["rows"]
    before = client.post("/api/analytics/dashboard", json={}).json()["totals"]["spending_cents"]
    client.patch(f"/api/transactions/{rows[0]['id']}", json={"is_excluded": True})
    after = client.post("/api/analytics/dashboard", json={}).json()["totals"]["spending_cents"]
    assert before - after == 134567


def test_filters_essential_and_categories(client: TestClient) -> None:
    import_file(client, "fi_op_2026_09.csv", "Checking")
    full = client.post("/api/analytics/dashboard", json={}).json()
    essential = client.post("/api/analytics/dashboard", json={"essential": "essential"}).json()
    discretionary = client.post(
        "/api/analytics/dashboard", json={"essential": "discretionary"}
    ).json()
    assert (
        essential["totals"]["spending_cents"] + discretionary["totals"]["spending_cents"]
        == full["totals"]["spending_cents"]
    )
    groceries = next(c for c in full["categories"] if c["name"] == "Groceries")
    only = client.post(
        "/api/analytics/dashboard", json={"include_categories": [groceries["id"]]}
    ).json()
    assert only["totals"]["spending_cents"] == groceries["value"]
    # Drill-down: the transactions page returns exactly the rows behind the tile.
    listing = client.post(
        "/api/transactions/search",
        json={
            "category_ids": [groceries["id"]],
            "include_transfers": False,
            "include_excluded": False,
            "limit": 1000,
        },
    ).json()
    assert -listing["sum_cents"] == groceries["value"]


def test_dashboard_views_present(client: TestClient) -> None:
    import_file(client, "fi_op_2026_09.csv", "Checking")
    import_file(client, "fi_op_2026_10.csv", "Checking")
    dash = client.post("/api/analytics/dashboard", json={}).json()
    assert dash["months"] == ["2026-09", "2026-10"]
    assert {n["name"] for n in dash["sankey"]["nodes"]} >= {"Income", "Needs", "Wants"}
    assert dash["merchants"][0]["sparkline"] and len(dash["merchants"]) <= 20
    assert dash["month_vs_average"]
    empty = client.post("/api/analytics/dashboard", json={"date_from": "2030-01-01"}).json()
    assert empty["empty"] is True


def test_five_years_of_data_is_fast(client: TestClient, session: Session) -> None:
    """Phase 4 done-when: charts load in under 1 second with 20,000 rows."""
    created = generate(session, rows=20000, years=5)
    assert created >= 19000
    started = time.perf_counter()
    dash = client.post("/api/analytics/dashboard", json={}).json()
    elapsed = time.perf_counter() - started
    assert len(dash["months"]) >= 59
    assert elapsed < 1.0, elapsed
    start = date.fromisoformat(dash["months"][0] + "-01")
    assert dash["totals"]["spending_cents"] == sql_sum(session, SPEND_SQL, start, date(2100, 1, 1))
    started = time.perf_counter()
    savings = client.get("/api/savings").json()
    assert time.perf_counter() - started < 2.0
    assert savings["findings"]
