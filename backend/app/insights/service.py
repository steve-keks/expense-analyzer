"""Glue between the database and the pure savings rules."""

from __future__ import annotations

import calendar
from datetime import date, timedelta
from typing import Any

from sqlmodel import Session, select

from ..data import add_months, category_index, load_frame, month_range
from ..models import FindingState, utcnow
from ..preferences import get_all as get_preferences
from . import rules
from .recurring import detect_series
from .types import Context, Finding, Series, Tx


def _end_of_month(month: str) -> date:
    year, mon = int(month[:4]), int(month[5:])
    return date(year, mon, calendar.monthrange(year, mon)[1])


def _window(session: Session, prefs: dict[str, Any]) -> tuple[list[Tx], list[Tx], Context] | None:
    frame = load_frame(session)
    if frame.empty:
        return None
    latest = frame["booked_on"].max().date()
    end_month = latest.strftime("%Y-%m")
    # A month that has barely started would drag every average down.
    if latest.day < 20 and frame["month"].nunique() > 1:
        end_month = add_months(end_month, -1)
    window = int(prefs.get("analysis_window_months", 12))
    candidate = month_range(add_months(end_month, -(window - 1)), end_month)
    months = [m for m in candidate if m in set(frame["month"])]
    cats = category_index(session)
    txs_all: list[Tx] = []
    for row in frame.itertuples(index=False):
        if row.flow != "expense":
            continue
        info = (
            cats.get(int(row.category_id))
            if row.category_id == row.category_id and row.category_id is not None
            else None
        )
        txs_all.append(
            Tx(
                id=int(row.id),
                booked_on=row.booked_on.date(),
                amount_cents=int(row.amount_cents),
                merchant=str(row.merchant),
                top_category=str(row.top_name),
                category=info.name if info else "Uncategorized",
                is_essential=bool(row.is_essential),
            )
        )
    in_window = [t for t in txs_all if t.month in set(months)]
    budgets = {c.path: c.budget_cents for c in cats.values() if c.budget_cents}
    essential = {c.top_name: c.is_essential for c in cats.values() if c.id == c.top_id}
    marks = {
        s.key.removeprefix("sub:"): s.status
        for s in session.exec(select(FindingState)).all()
        if s.key.startswith("sub:")
    }
    ctx = Context(
        as_of=_end_of_month(end_month),
        months=months,
        prefs=prefs,
        budgets=budgets,
        essential=essential,
        subscription_marks=marks,
    )
    return txs_all, in_window, ctx


def _series(txs_all: list[Tx], ctx: Context) -> list[Series]:
    return detect_series(
        txs_all,
        ctx.as_of,
        amount_tolerance=float(ctx.prefs.get("recurring_amount_tolerance", 0.10)),
        day_tolerance=int(ctx.prefs.get("recurring_day_tolerance", 3)),
    )


def compute_findings(
    session: Session,
) -> tuple[list[Finding], list[Series], Context | None, list[Tx]]:
    prefs = get_preferences(session)
    loaded = _window(session, prefs)
    if loaded is None:
        return [], [], None, []
    txs_all, txs, ctx = loaded
    series = _series(txs_all, ctx)
    window_ids = {t.id for t in txs}
    findings = rules.subscriptions(series, ctx)
    for finding in findings:  # subscriptions: count only charges inside the window
        finding.tx_ids = [i for i in finding.tx_ids if i in window_ids] or finding.tx_ids[-1:]
    for rule in rules.TX_RULES:
        findings.extend(rule(txs, ctx))
    findings = rules.protected_filter(findings, list(prefs.get("protected_categories", [])))
    amounts = {t.id: t.amount_cents for t in txs_all}
    return rules.deduplicate(findings, amounts), series, ctx, txs_all


def _scope_monthly(txs: list[Tx], scope: dict[str, Any], months: list[str]) -> float:
    if not months:
        return 0.0
    wanted = set(months)

    def in_scope(t: Tx) -> bool:
        if "merchants" in scope:
            return t.merchant in scope["merchants"]
        if "categories" in scope:
            return t.top_category in scope["categories"]
        if "category" in scope:
            top, _, sub = str(scope["category"]).partition(" > ")
            return t.top_category == top and (not sub or t.category == sub)
        return False

    return sum(t.spend for t in txs if t.month in wanted and in_scope(t)) / len(months)


def savings_overview(session: Session) -> dict[str, Any]:
    prefs = get_preferences(session)
    findings, series, ctx, txs_all = compute_findings(session)
    if ctx is None:
        return {"empty": True}
    states = {s.key: s for s in session.exec(select(FindingState)).all()}
    today = date.today()

    active, done, dismissed, snoozed = [], [], [], []
    for finding in findings:
        state = states.get(finding.key)
        payload = _finding_json(finding)
        if state is None:
            active.append(payload)
        elif state.status == "dismissed":
            dismissed.append(payload)
        elif state.status == "snoozed" and state.until and state.until > today:
            snoozed.append({**payload, "until": state.until.isoformat()})
        elif state.status == "done":
            done.append({**payload, **_progress(state, txs_all, ctx)})
        else:
            active.append(payload)
    # Findings marked done that no longer fire still show their progress.
    current_keys = {f.key for f in findings}
    for key, state in states.items():
        if state.status == "done" and key not in current_keys and not key.startswith("sub:"):
            done.append(
                {
                    "key": key,
                    "title": state.scope.get("title", key),
                    "rule": state.scope.get("rule", ""),
                    "yearly_cents": 0,
                    "monthly_cents": 0,
                    "tx_ids": [],
                    **_progress(state, txs_all, ctx),
                }
            )

    frame = load_frame(session)
    window = frame[frame["month"].isin(ctx.months)]
    months = max(1, len(ctx.months))
    income = int(window.loc[window["flow"] == "income", "amount_cents"].sum()) / months
    spending = int(window["spend_cents"].sum()) / months
    rate = (income - spending) / income if income > 0 else None
    target = float(prefs.get("savings_rate_target", 0.2))
    potential_year = sum(f["yearly_cents"] for f in active)
    potential_month = potential_year / 12
    projected = (income - spending + potential_month) / income if income > 0 else None
    gap = max(0.0, target * income - (income - spending)) if income > 0 else None

    protected = set(prefs.get("protected_categories", []))
    expenses = window[window["flow"] == "expense"]
    what_if = []
    for (top_name, color, essential), group in expenses.groupby(
        ["top_name", "color", "is_essential"]
    ):
        if essential or top_name in protected or top_name == "Uncategorized":
            continue
        monthly = int(group["spend_cents"].sum()) / months
        if monthly > 0:
            what_if.append({"category": top_name, "color": color, "monthly_cents": round(monthly)})
    what_if.sort(key=lambda c: -c["monthly_cents"])

    return {
        "empty": False,
        "window": {
            "months": ctx.months,
            "from": ctx.months[0] if ctx.months else None,
            "to": ctx.months[-1] if ctx.months else None,
        },
        "headline": {
            "income_monthly_cents": round(income),
            "spending_monthly_cents": round(spending),
            "savings_rate": round(rate, 4) if rate is not None else None,
            "target_rate": target,
            "gap_monthly_cents": round(gap) if gap is not None else None,
            "potential_monthly_cents": round(potential_month),
            "potential_yearly_cents": potential_year,
            "projected_rate": round(projected, 4) if projected is not None else None,
        },
        "findings": active,
        "done": done,
        "snoozed": snoozed,
        "dismissed": dismissed,
        "subscriptions": [_series_json(s, states) for s in series],
        "what_if": what_if,
    }


def _finding_json(f: Finding) -> dict[str, Any]:
    return {
        "key": f.key,
        "rule": f.rule,
        "title": f.title,
        "reason": f.reason,
        "formula": f.formula,
        "yearly_cents": f.yearly_cents,
        "monthly_cents": f.monthly_cents,
        "tx_ids": f.tx_ids,
        "category": f.category,
        "merchant": f.merchant,
        "scope": f.scope,
        "extra": f.extra,
    }


def _series_json(s: Series, states: dict[str, FindingState]) -> dict[str, Any]:
    state = states.get(f"sub:{s.merchant}")
    return {
        "merchant": s.merchant,
        "period": s.period,
        "category": s.category,
        "top_category": s.top_category,
        "count": len(s.tx_ids),
        "tx_ids": s.tx_ids,
        "first_date": s.dates[0].isoformat(),
        "last_date": s.dates[-1].isoformat(),
        "next_expected": s.next_expected.isoformat(),
        "active": s.active,
        "last_amount_cents": s.last_amount,
        "first_amount_cents": s.first_amount,
        "yearly_cents": s.yearly_cents,
        "price_increase_cents": s.price_increase_cents,
        "dates": [d.isoformat() for d in s.dates],
        "mark": state.status if state else None,
    }


def _progress(state: FindingState, txs: list[Tx], ctx: Context) -> dict[str, Any]:
    marked_month = state.updated_at.strftime("%Y-%m")
    latest = max((t.month for t in txs), default=marked_month)
    after = [
        m
        for m in month_range(add_months(marked_month, 1), add_months(marked_month, 3))
        if m <= latest
    ]
    if not after or state.baseline_cents_month is None:
        return {
            "status": "done",
            "marked_on": state.updated_at.date().isoformat(),
            "baseline_monthly_cents": state.baseline_cents_month,
            "after_monthly_cents": None,
            "realized_yearly_cents": None,
            "months_tracked": 0,
        }
    after_avg = _scope_monthly(txs, state.scope, after)
    realized = round((state.baseline_cents_month - after_avg) * 12)
    return {
        "status": "done",
        "marked_on": state.updated_at.date().isoformat(),
        "baseline_monthly_cents": state.baseline_cents_month,
        "after_monthly_cents": round(after_avg),
        "realized_yearly_cents": realized,
        "months_tracked": len(after),
    }


def set_finding_state(session: Session, key: str, action: str) -> FindingState | None:
    """Apply dismiss / snooze / done / reset to a finding, or keep / review to a
    subscription (key ``sub:<MERCHANT>``)."""
    state = session.get(FindingState, key)
    if action == "reset":
        if state is not None:
            session.delete(state)
            session.commit()
        return None
    if action not in {"dismissed", "snoozed", "done", "keep", "review"}:
        raise ValueError(f"unknown action {action}")
    if state is None:
        state = FindingState(key=key, status=action)
    state.status = action
    state.updated_at = utcnow()
    state.until = date.today() + timedelta(days=91) if action == "snoozed" else None
    if action == "done":
        findings, _series_list, ctx, txs = compute_findings(session)
        finding = next((f for f in findings if f.key == key), None)
        if finding is not None and ctx is not None:
            this_month = date.today().strftime("%Y-%m")
            before = month_range(add_months(this_month, -3), add_months(this_month, -1))
            baseline = _scope_monthly(txs, finding.scope, before)
            if baseline == 0:
                baseline = _scope_monthly(txs, finding.scope, ctx.months[-3:])
            state.baseline_cents_month = round(baseline)
            state.scope = {**finding.scope, "title": finding.title, "rule": finding.rule}
    session.add(state)
    session.commit()
    return state
