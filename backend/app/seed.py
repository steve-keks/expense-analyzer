"""Seed categories and rules on first run."""

from __future__ import annotations

from sqlmodel import Session, select

from .categorize.taxonomy import SEED_RULES, TAXONOMY
from .models import Category, Rule

SEED_RULE_PRIORITY = 1000


def seed_rule_spec(pattern: str) -> tuple[str, str]:
    """Short tokens match as whole words (``\\bVR\\b``), longer ones as substrings."""
    import re

    if len(pattern) <= 4 and re.fullmatch(r"[\wÄÖÜäöü&+.-]+", pattern):
        return "regex", rf"(?<![\w]){re.escape(pattern)}(?![\w])"
    return "contains", pattern


def category_paths(session: Session) -> dict[str, int]:
    cats = session.exec(select(Category)).all()
    by_id = {c.id: c for c in cats}
    paths: dict[str, int] = {}
    for c in cats:
        assert c.id is not None
        if c.parent_id is None:
            paths[c.name] = c.id
        else:
            paths[f"{by_id[c.parent_id].name} > {c.name}"] = c.id
    return paths


def ensure_seed_data(session: Session) -> None:
    if session.exec(select(Category)).first() is not None:
        return
    for name, kind, color, icon, essential, subs in TAXONOMY:
        parent = Category(name=name, kind=kind, color=color, icon=icon, is_essential=essential)
        session.add(parent)
        session.flush()
        for sub in subs:
            session.add(
                Category(
                    name=sub,
                    parent_id=parent.id,
                    kind=kind,
                    color=color,
                    icon=icon,
                    is_essential=essential,
                )
            )
    session.flush()
    paths = category_paths(session)
    for index, (pattern, path) in enumerate(SEED_RULES):
        match_type, rule_pattern = seed_rule_spec(pattern)
        session.add(
            Rule(
                priority=SEED_RULE_PRIORITY + index,
                match_field="any",
                match_type=match_type,
                pattern=rule_pattern,
                category_id=paths[path],
                created_from="seed",
            )
        )
    session.commit()
