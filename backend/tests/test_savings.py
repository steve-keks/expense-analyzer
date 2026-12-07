"""Each savings rule against a hand-built transaction set with an expected EUR amount."""

from __future__ import annotations

from datetime import date, timedelta
from itertools import count

from fastapi.testclient import TestClient
from sqlmodel import Session

from app.data import month_range
from app.insights import rules
from app.insights.recurring import detect_series
from app.insights.types import Context, Tx
from app.preferences import DEFAULTS
from app.synthetic import generate

_ids = count(1)
MONTHS_12 = month_range("2026-01", "2026-12")
ESSENTIAL = {
    "Groceries": True,
    "Housing": True,
    "Utilities": True,
    "Insurance": True,
    "Phone and internet": True,
    "Eating out": False,
    "Takeaway": False,
    "Subscriptions": False,
    "Fees and interest": False,
    "Shopping": False,
}


def tx(day: date, cents: int, merchant: str, top: str, sub: str | None = None) -> Tx:
    return Tx(
        id=next(_ids),
        booked_on=day,
        amount_cents=-cents,
        merchant=merchant,
        top_category=top,
        category=sub or top,
        is_essential=ESSENTIAL.get(top, False),
    )


def ctx(months: list[str] = MONTHS_12, **overrides: object) -> Context:
    prefs = {**DEFAULTS, **overrides.pop("prefs", {})}  # type: ignore[dict-item]
    as_of = date.fromisoformat(months[-1] + "-28")
    return Context(as_of=as_of, months=months, prefs=prefs, essential=ESSENTIAL, **overrides)  # type: ignore[arg-type]


def monthly(
    merchant: str,
    cents: list[int],
    top: str,
    sub: str | None = None,
    start: date = date(2026, 1, 5),
) -> list[Tx]:
    result = []
    for i, amount in enumerate(cents):
        month = (start.month - 1 + i) % 12 + 1
        year = start.year + (start.month - 1 + i) // 12
        result.append(tx(date(year, month, start.day), amount, merchant, top, sub))
    return result


# 1. Subscriptions -------------------------------------------------------------------


def test_recurring_detection_monthly_and_yearly() -> None:
    netflix = monthly("NETFLIX", [1599] * 12, "Subscriptions", "Streaming video")
    insurance = [
        tx(date(2025, 3, 1), 24000, "IF", "Insurance"),
        tx(date(2026, 3, 2), 25200, "IF", "Insurance"),
    ]
    groceries = [
        tx(date(2026, 1, 1) + timedelta(days=d), 2000, "PRISMA", "Groceries")
        for d in range(0, 300, 4)
    ]
    found = {
        s.merchant: s for s in detect_series(netflix + insurance + groceries, date(2026, 12, 20))
    }
    assert found["NETFLIX"].period == "monthly"
    assert found["NETFLIX"].yearly_cents == 1599 * 12
    assert found["NETFLIX"].next_expected == date(2026, 12, 5) + timedelta(days=30)
    assert found["IF"].period == "yearly" and found["IF"].yearly_cents == 25200
    assert "PRISMA" not in found


def test_subscriptions_price_increase_and_overlap() -> None:
    netflix = monthly("NETFLIX", [1299] * 6 + [1599] * 6, "Subscriptions", "Streaming video")
    disney = monthly("DISNEY PLUS", [999] * 12, "Subscriptions", "Streaming video")
    spotify = monthly("SPOTIFY", [999] * 6 + [1199] * 6, "Subscriptions", "Music")
    series = detect_series(netflix + disney + spotify, date(2026, 12, 20))
    findings = {f.key: f for f in rules.subscriptions(series, ctx())}
    overlap = findings["subscriptions:overlap:Streaming video"]
    assert overlap.yearly_cents == 999 * 12  # the cheaper overlapping service
    assert set(overlap.extra["merchants"]) == {"NETFLIX", "DISNEY PLUS"}
    price = findings["subscriptions:price:SPOTIFY"]
    assert price.yearly_cents == (1199 - 999) * 12
    # Kept subscriptions are not suggested.
    kept = rules.subscriptions(series, ctx(subscription_marks={"SPOTIFY": "keep"}))
    assert "subscriptions:price:SPOTIFY" not in {f.key for f in kept}
    review = rules.subscriptions(series, ctx(subscription_marks={"SPOTIFY": "review"}))
    assert next(f for f in review if f.merchant == "SPOTIFY").yearly_cents == 1199 * 12


# 2. Budget overrun ------------------------------------------------------------------


def test_budget_overrun() -> None:
    txs = monthly("WOLT", [30000] * 12, "Takeaway")
    findings = rules.budget_overrun(txs, ctx(budgets={"Takeaway": 20000}))
    assert len(findings) == 1
    assert findings[0].yearly_cents == (30000 - 20000) * 12
    assert rules.budget_overrun(txs, ctx(budgets={"Takeaway": 40000})) == []


# 3. Spending creep ------------------------------------------------------------------


def test_spending_creep() -> None:
    txs = monthly("ZALANDO", [10000] * 9 + [20000] * 3, "Shopping")
    findings = rules.spending_creep(txs, ctx())
    avg_all = (10000 * 9 + 20000 * 3) / 12  # 12 500
    assert findings[0].yearly_cents == round((20000 - avg_all) * 12)  # 90 000 = 900 €
    flat = monthly("ZALANDO", [10000] * 12, "Shopping")
    assert rules.spending_creep(flat, ctx()) == []


# 4. Frequent small purchases --------------------------------------------------------


def test_frequent_small_purchases() -> None:
    coffees = [
        tx(date(2026, m, d), 450, "ROBERTS COFFEE", "Eating out", "Cafés")
        for m in range(1, 13)
        for d in range(1, 11)
    ]  # 10 per month
    big = [tx(date(2026, m, 15), 5000, "ROBERTS COFFEE", "Eating out") for m in range(1, 13)]
    findings = rules.frequent_small_purchases(coffees + big, ctx())
    assert len(findings) == 1
    yearly_total = 450 * 10 * 12
    assert findings[0].yearly_cents == round(yearly_total * 0.25)
    assert len(findings[0].tx_ids) == 120  # only the small purchases
    few = coffees[:60]  # 5 per month
    assert rules.frequent_small_purchases(few, ctx()) == []


# 5. Fees and interest ---------------------------------------------------------------


def test_fees_are_fully_avoidable() -> None:
    fees = monthly("PALVELUMAKSUT", [690] * 12, "Fees and interest", "Bank fees")
    late = [tx(date(2026, 4, 2), 500, "MUISTUTUSMAKSU", "Fees and interest", "Late fees")]
    findings = {f.key: f for f in rules.fees_and_interest(fees + late, ctx())}
    assert findings["fees:Bank fees"].yearly_cents == 690 * 12
    assert findings["fees:Late fees"].yearly_cents == 500


# 6. Eating out vs. groceries --------------------------------------------------------


def test_eating_out_share() -> None:
    groceries = monthly("PRISMA", [30000] * 12, "Groceries", "Supermarket")
    eating = monthly("RAVINTOLA", [20000] * 12, "Eating out", "Restaurants")
    findings = rules.eating_out_share(groceries + eating, ctx())
    share, food = 20000 / 50000, 50000
    expected = round((share - 0.35) * food * 12 * 0.25)  # 0.05 × 500 € × 12 × 25% = 75 €
    assert findings[0].yearly_cents == expected == 7500
    assert rules.eating_out_share(groceries + monthly("R", [10000] * 12, "Eating out"), ctx()) == []


# 7. Rising fixed bills --------------------------------------------------------------


def test_rising_fixed_bills() -> None:
    bills = monthly(
        "HELEN", [5000] * 12 + [6000] * 12, "Utilities", "Electricity", start=date(2025, 1, 12)
    )
    months = month_range("2026-01", "2026-12")
    findings = rules.rising_fixed_bills(bills, ctx(months))
    assert findings[0].yearly_cents == (6000 - 5000) * 12
    small = monthly("HELEN", [5000] * 12 + [5200] * 12, "Utilities", start=date(2025, 1, 12))
    assert rules.rising_fixed_bills(small, ctx(months)) == []


# Cross-rule guarantees --------------------------------------------------------------


def test_no_transaction_counts_twice() -> None:
    coffees = [
        tx(date(2026, m, d), 450, "CAFE", "Eating out", "Cafés")
        for m in range(1, 13)
        for d in range(1, 11)
    ]
    groceries = monthly("PRISMA", [20000] * 12, "Groceries")
    late = [
        tx(date(2026, m, 20), 4000 if m > 9 else 1000, "CAFE", "Eating out", "Cafés")
        for m in range(1, 13)
    ]
    txs = coffees + groceries + late
    c = ctx(budgets={"Eating out": 3000})
    findings = []
    for rule in rules.TX_RULES:
        findings.extend(rule(txs, c))
    assert len(findings) >= 3  # budget, creep, small purchases and food share overlap
    amounts = {t.id: t.amount_cents for t in txs}
    unique = rules.deduplicate(findings, amounts)
    seen: set[int] = set()
    for finding in unique:
        assert not (set(finding.tx_ids) & seen), finding.key
        seen.update(finding.tx_ids)
    assert unique == sorted(unique, key=lambda f: -f.yearly_cents)


def test_protected_categories_are_never_suggested() -> None:
    rent = monthly("VUOKRA", [100000] * 9 + [150000] * 3, "Housing", "Rent")
    findings = rules.spending_creep(rent, ctx())
    assert findings
    assert rules.protected_filter(findings, ["Housing"]) == []


def test_savings_api_states(client: TestClient, session: Session) -> None:
    generate(session, rows=3000, years=2, end=date(2026, 11, 30))
    overview = client.get("/api/savings").json()
    assert overview["findings"] and overview["subscriptions"] and overview["what_if"]
    headline = overview["headline"]
    assert headline["potential_yearly_cents"] == sum(
        f["yearly_cents"] for f in overview["findings"]
    )
    ids = [i for f in overview["findings"] for i in f["tx_ids"]]
    assert len(ids) == len(set(ids))
    first, second, third = overview["findings"][:3]
    client.post(f"/api/savings/state/{first['key']}", json={"action": "dismissed"})
    client.post(f"/api/savings/state/{second['key']}", json={"action": "snoozed"})
    client.post(f"/api/savings/state/{third['key']}", json={"action": "done"})
    after = client.get("/api/savings").json()
    keys = {f["key"] for f in after["findings"]}
    assert first["key"] not in keys and second["key"] not in keys and third["key"] not in keys
    assert after["dismissed"][0]["key"] == first["key"]
    assert after["snoozed"][0]["until"]
    assert after["done"][0]["baseline_monthly_cents"] is not None
    sub = overview["subscriptions"][0]["merchant"]
    client.post(f"/api/savings/state/sub:{sub}", json={"action": "keep"})
    marks = {s["merchant"]: s["mark"] for s in client.get("/api/savings").json()["subscriptions"]}
    assert marks[sub] == "keep"
    client.post(f"/api/savings/state/{first['key']}", json={"action": "reset"})
    assert first["key"] in {f["key"] for f in client.get("/api/savings").json()["findings"]}
