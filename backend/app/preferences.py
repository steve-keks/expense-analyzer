"""User preferences (spec section 7) with defaults."""

from __future__ import annotations

from typing import Any

from sqlmodel import Session, select

from .categorize.taxonomy import DEFAULT_PROTECTED
from .models import Preference

DEFAULTS: dict[str, Any] = {
    "savings_rate_target": 0.20,
    "protected_categories": DEFAULT_PROTECTED,
    "cut_willingness_discretionary": 0.25,
    "cut_willingness_essential": 0.0,
    "cut_willingness_overrides": {},  # top-level category name -> fraction
    "small_purchase_threshold_cents": 1500,
    "small_purchase_min_per_month": 8,
    "trend_sensitivity": 0.15,
    "recurring_amount_tolerance": 0.10,
    "recurring_day_tolerance": 3,
    "analysis_window_months": 12,
    "eating_out_share_limit": 0.35,
    "fixed_bill_increase_limit": 0.10,
    "llm_enabled": False,
    "llm_model": "qwen2.5:7b",
    "own_account_terms": [],
}


def get_all(session: Session) -> dict[str, Any]:
    values = dict(DEFAULTS)
    for pref in session.exec(select(Preference)).all():
        values[pref.key] = pref.value
    return values


def set_many(session: Session, updates: dict[str, Any]) -> dict[str, Any]:
    for key, value in updates.items():
        if key not in DEFAULTS:
            raise KeyError(key)
        pref = session.get(Preference, key)
        if pref is None:
            session.add(Preference(key=key, value=value))
        else:
            pref.value = value
            session.add(pref)
    session.commit()
    return get_all(session)
