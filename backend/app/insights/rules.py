"""The seven savings rules (spec section 7) as pure functions.

Each rule takes expense transactions (``Tx``, amount < 0 means money out) for the
analysis window plus a ``Context`` and returns ``Finding`` objects with an estimated
EUR/year amount, the transactions behind it and a plain-language reason.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable

from .types import Context, Finding, Series, Tx

FOOD = ("Groceries", "Eating out", "Takeaway")
EATING_OUT = ("Eating out", "Takeaway")
FIXED_BILLS = ("Utilities", "Insurance", "Phone and internet")
FEES = "Fees and interest"


def eur(cents: int | float) -> str:
    value = f"{abs(cents) / 100:,.2f}".replace(",", " ").replace(".", ",")
    return f"{'-' if cents < 0 else ''}{value} €"


def _monthly_avg(total: int, months: int) -> float:
    return total / months if months else 0.0


def _in(txs: list[Tx], months: list[str] | set[str]) -> list[Tx]:
    wanted = set(months)
    return [t for t in txs if t.month in wanted]


# 1. Subscriptions -------------------------------------------------------------------


def subscriptions(series: list[Series], ctx: Context) -> list[Finding]:
    findings: list[Finding] = []
    active = [s for s in series if s.active and ctx.subscription_marks.get(s.merchant) != "keep"]
    # Overlapping services: two or more active subscriptions in the same subcategory.
    by_category: dict[tuple[str, str], list[Series]] = defaultdict(list)
    for s in active:
        if s.top_category == "Subscriptions":
            by_category[(s.top_category, s.category)].append(s)
    overlapping: set[str] = set()
    for (_top, category), group in by_category.items():
        if len(group) < 2:
            continue
        group.sort(key=lambda s: -s.yearly_cents)
        cheaper = group[1:]
        yearly = sum(s.yearly_cents for s in cheaper)
        names = ", ".join(s.merchant for s in group)
        overlapping.update(s.merchant for s in group)
        findings.append(
            Finding(
                key=f"subscriptions:overlap:{category}",
                rule="subscriptions",
                title=f"Overlapping {category.lower()} services",
                reason=f"You pay for {len(group)} {category.lower()} services at the same time: "
                f"{names}. Keeping only the most-used one saves the others.",
                formula=" + ".join(f"{eur(s.last_amount)} × {s.per_year}" for s in cheaper)
                + f" = {eur(yearly)}/year",
                yearly_cents=yearly,
                tx_ids=[i for s in cheaper for i in s.tx_ids],
                category="Subscriptions",
                scope={"merchants": [s.merchant for s in cheaper]},
                extra={"merchants": [s.merchant for s in group]},
            )
        )
    for s in active:
        if s.merchant in overlapping:
            continue
        if ctx.subscription_marks.get(s.merchant) == "review":
            findings.append(
                Finding(
                    key=f"subscriptions:review:{s.merchant}",
                    rule="subscriptions",
                    title=f"Cancel {s.merchant.title()}?",
                    reason=f"You marked this {s.period} payment for review. Cancelling it saves "
                    f"the full yearly cost.",
                    formula=f"{eur(s.last_amount)} × {s.per_year} = {eur(s.yearly_cents)}/year",
                    yearly_cents=s.yearly_cents,
                    tx_ids=list(s.tx_ids),
                    category=s.top_category,
                    merchant=s.merchant,
                    scope={"merchants": [s.merchant]},
                )
            )
        elif s.price_increase_cents > 0:
            increase = s.price_increase_cents * s.per_year
            findings.append(
                Finding(
                    key=f"subscriptions:price:{s.merchant}",
                    rule="subscriptions",
                    title=f"{s.merchant.title()} got more expensive",
                    reason=f"The {s.period} charge rose from {eur(s.first_amount)} to "
                    f"{eur(s.last_amount)} since {s.dates[0]:%b %Y}. Check for a cheaper "
                    f"plan or cancel.",
                    formula=f"({eur(s.last_amount)} − {eur(s.first_amount)}) × {s.per_year} = "
                    f"{eur(increase)}/year",
                    yearly_cents=increase,
                    tx_ids=list(s.tx_ids),
                    category=s.top_category,
                    merchant=s.merchant,
                    scope={"merchants": [s.merchant]},
                )
            )
    return findings


# 2. Budget overrun ------------------------------------------------------------------


def budget_overrun(txs: list[Tx], ctx: Context) -> list[Finding]:
    findings = []
    months = len(ctx.months)
    if not months:
        return []
    for name, budget in ctx.budgets.items():
        if not budget:
            continue
        top, _, sub = name.partition(" > ")
        members = [t for t in txs if t.top_category == top and (not sub or t.category == sub)]
        avg = _monthly_avg(sum(t.spend for t in members), months)
        excess = avg - budget
        if excess <= 0:
            continue
        yearly = round(excess * 12)
        findings.append(
            Finding(
                key=f"budget:{name}",
                rule="budget_overrun",
                title=f"{name} is over budget",
                reason=f"You spend {eur(avg)} per month on {name} on average, "
                f"{eur(excess)} more than your budget of {eur(budget)}.",
                formula=f"({eur(avg)} − {eur(budget)}) × 12 = {eur(yearly)}/year",
                yearly_cents=yearly,
                tx_ids=[t.id for t in members],
                category=top,
                scope={"category": name},
            )
        )
    return findings


# 3. Spending creep ------------------------------------------------------------------


def spending_creep(txs: list[Tx], ctx: Context) -> list[Finding]:
    if len(ctx.months) < 6:
        return []
    sensitivity = float(ctx.prefs.get("trend_sensitivity", 0.15))
    recent_months = ctx.months[-3:]
    findings = []
    by_top: dict[str, list[Tx]] = defaultdict(list)
    for t in txs:
        by_top[t.top_category].append(t)
    for top, members in by_top.items():
        avg_all = _monthly_avg(sum(t.spend for t in members), len(ctx.months))
        recent = _in(members, recent_months)
        avg_recent = _monthly_avg(sum(t.spend for t in recent), len(recent_months))
        if avg_all <= 0 or avg_recent <= avg_all * (1 + sensitivity):
            continue
        diff = avg_recent - avg_all
        yearly = round(diff * 12)
        findings.append(
            Finding(
                key=f"creep:{top}",
                rule="spending_creep",
                title=f"{top} spending is creeping up",
                reason=f"The last 3 months averaged {eur(avg_recent)} per month, "
                f"{(avg_recent / avg_all - 1):.0%} above your {len(ctx.months)}-month "
                f"average of {eur(avg_all)}.",
                formula=f"({eur(avg_recent)} − {eur(avg_all)}) × 12 = {eur(yearly)}/year",
                yearly_cents=yearly,
                tx_ids=[t.id for t in recent],
                category=top,
                scope={"category": top},
            )
        )
    return findings


# 4. Frequent small purchases --------------------------------------------------------


def frequent_small_purchases(txs: list[Tx], ctx: Context) -> list[Finding]:
    threshold = int(ctx.prefs.get("small_purchase_threshold_cents", 1500))
    per_month_min = int(ctx.prefs.get("small_purchase_min_per_month", 8))
    months = len(ctx.months)
    if not months:
        return []
    small: dict[str, list[Tx]] = defaultdict(list)
    for t in txs:
        if 0 < t.spend < threshold and t.merchant:
            small[t.merchant].append(t)
    findings = []
    for merchant, members in small.items():
        per_month = len(members) / months
        if per_month < per_month_min:
            continue
        top = max(
            {t.top_category for t in members},
            key=lambda c: sum(1 for t in members if t.top_category == c),
        )
        willingness = ctx.cut_willingness(top)
        yearly_total = sum(t.spend for t in members) / months * 12
        yearly = round(yearly_total * willingness)
        if yearly <= 0:
            continue
        findings.append(
            Finding(
                key=f"small:{merchant}",
                rule="frequent_small_purchases",
                title=f"Frequent small purchases at {merchant.title()}",
                reason=f"{per_month:.1f} purchases per month under {eur(threshold)} add up to "
                f"{eur(yearly_total)} per year. Cutting back by {willingness:.0%} saves the "
                f"amount shown.",
                formula=f"{eur(yearly_total)}/year × {willingness:.0%} = {eur(yearly)}/year",
                yearly_cents=yearly,
                tx_ids=[t.id for t in members],
                category=top,
                merchant=merchant,
                scope={"merchants": [merchant]},
            )
        )
    return findings


# 5. Fees and interest ---------------------------------------------------------------


def fees_and_interest(txs: list[Tx], ctx: Context) -> list[Finding]:
    months = len(ctx.months)
    if not months:
        return []
    by_sub: dict[str, list[Tx]] = defaultdict(list)
    for t in txs:
        if t.top_category == FEES and t.spend > 0:
            by_sub[t.category].append(t)
    findings = []
    for sub, members in by_sub.items():
        total = sum(t.spend for t in members)
        yearly = round(total / months * 12)
        label = sub if sub != FEES else "Fees"
        findings.append(
            Finding(
                key=f"fees:{sub}",
                rule="fees_and_interest",
                title=f"{label}: avoidable costs",
                reason=f"{len(members)} charge(s) totalling {eur(total)} in the last {months} "
                f"month(s). Fees and interest are treated as 100% avoidable: switch to a "
                f"free account or card, pay on time, avoid overdrafts.",
                formula=f"{eur(total)} ÷ {months} × 12 = {eur(yearly)}/year",
                yearly_cents=yearly,
                tx_ids=[t.id for t in members],
                category=FEES,
                scope={"category": f"{FEES} > {sub}" if sub != FEES else FEES},
            )
        )
    return findings


# 6. Eating out vs. groceries --------------------------------------------------------


def eating_out_share(txs: list[Tx], ctx: Context) -> list[Finding]:
    months = len(ctx.months)
    if not months:
        return []
    limit = float(ctx.prefs.get("eating_out_share_limit", 0.35))
    food = [
        t
        for t in txs
        if t.top_category in FOOD and t.category != "Alcohol" and t.category != "Drugstore"
    ]
    eating = [t for t in food if t.top_category in EATING_OUT]
    food_total = sum(t.spend for t in food)
    if food_total <= 0:
        return []
    share = sum(t.spend for t in eating) / food_total
    if share <= limit:
        return []
    food_monthly = food_total / months
    willingness = ctx.cut_willingness("Eating out")
    yearly = round((share - limit) * food_monthly * 12 * willingness)
    if yearly <= 0:
        return []
    return [
        Finding(
            key="food:eating_out_share",
            rule="eating_out_share",
            title="Eating out is a large share of food spending",
            reason=f"Eating out and takeaway are {share:.0%} of your food spending "
            f"({eur(food_monthly)}/month), above your limit of {limit:.0%}.",
            formula=f"({share:.0%} − {limit:.0%}) × {eur(food_monthly)} × 12 × {willingness:.0%} "
            f"= {eur(yearly)}/year",
            yearly_cents=yearly,
            tx_ids=[t.id for t in eating],
            category="Eating out",
            scope={"categories": list(EATING_OUT)},
        )
    ]


# 7. Rising fixed bills --------------------------------------------------------------


def rising_fixed_bills(txs: list[Tx], ctx: Context) -> list[Finding]:
    """Utilities, insurance and phone bills up more than the limit year over year.

    Compares the monthly average of the last 3 months with the same 3 months a year
    earlier, per merchant.
    """
    limit = float(ctx.prefs.get("fixed_bill_increase_limit", 0.10))
    from ..data import add_months

    last = ctx.as_of.strftime("%Y-%m")
    recent = [add_months(last, -i) for i in range(3)]
    year_ago = [add_months(m, -12) for m in recent]
    by_merchant: dict[str, list[Tx]] = defaultdict(list)
    for t in txs:
        if t.top_category in FIXED_BILLS and t.merchant:
            by_merchant[t.merchant].append(t)
    findings = []
    for merchant, members in by_merchant.items():
        now = _in(members, recent)
        before = _in(members, year_ago)
        if not now or not before:
            continue
        now_avg = sum(t.spend for t in now) / 3
        before_avg = sum(t.spend for t in before) / 3
        if before_avg <= 0 or now_avg <= before_avg * (1 + limit):
            continue
        yearly = round((now_avg - before_avg) * 12)
        top = members[-1].top_category
        findings.append(
            Finding(
                key=f"fixed:{merchant}",
                rule="rising_fixed_bills",
                title=f"{merchant.title()} costs more than a year ago",
                reason=f"{top} bill averaged {eur(now_avg)}/month recently vs. {eur(before_avg)} a "
                f"year ago ({now_avg / before_avg - 1:+.0%}). Compare offers.",
                formula=f"({eur(now_avg)} − {eur(before_avg)}) × 12 = {eur(yearly)}/year",
                yearly_cents=yearly,
                tx_ids=[t.id for t in now],
                category=top,
                merchant=merchant,
                scope={"merchants": [merchant]},
            )
        )
    return findings


TX_RULES: list[Callable[[list[Tx], Context], list[Finding]]] = [
    budget_overrun,
    spending_creep,
    frequent_small_purchases,
    fees_and_interest,
    eating_out_share,
    rising_fixed_bills,
]


def deduplicate(findings: list[Finding], amounts: dict[int, int]) -> list[Finding]:
    """A transaction counts toward at most one finding: the one with the highest estimate.

    Lower-ranked findings lose overlapping transactions and their estimate is scaled by
    the share of spending that remains; findings left with nothing are dropped.
    """
    claimed: set[int] = set()
    result = []
    for finding in sorted(findings, key=lambda f: -f.yearly_cents):
        if finding.yearly_cents <= 0:
            continue
        remaining = [i for i in finding.tx_ids if i not in claimed]
        if not remaining:
            continue
        if len(remaining) < len(finding.tx_ids):
            total = sum(abs(amounts.get(i, 0)) for i in finding.tx_ids)
            kept = sum(abs(amounts.get(i, 0)) for i in remaining)
            share = kept / total if total else 0
            finding.yearly_cents = round(finding.yearly_cents * share)
            finding.formula += f" · scaled to {share:.0%} (overlap with a larger finding)"
            if finding.yearly_cents <= 0:
                continue
        finding.tx_ids = remaining
        claimed.update(remaining)
        result.append(finding)
    return result


def protected_filter(findings: list[Finding], protected: list[str]) -> list[Finding]:
    blocked = set(protected)
    return [f for f in findings if f.category not in blocked or f.rule == "fees_and_interest"]
