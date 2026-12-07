"""Deterministic categorization cascade (spec section 5).

1. transfer detection  2. user rules  3. learned merchant map  4. seed rules
5. local LLM (optional, see ``llm.py``)  6. uncategorized
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta

from sqlmodel import Session, col, select

from ..models import Account, Category, Rule, Transaction
from ..preferences import get_all as get_preferences

USER_RULE_CONFIDENCE = 0.97
SEED_RULE_CONFIDENCE = 0.9
REVIEW_THRESHOLD = 0.7


@dataclass
class Item:
    """What the engine needs to know about one transaction."""

    merchant: str
    counterparty: str
    description: str
    amount_cents: int
    account_id: int | None = None
    booked_on: date | None = None


@dataclass
class Result:
    category_id: int | None
    source: str  # transfer | rule | learned | llm | manual | none
    confidence: float
    detail: str
    is_transfer: bool = False
    rule_id: int | None = None

    @property
    def needs_review(self) -> bool:
        return self.category_id is None or self.confidence < REVIEW_THRESHOLD


def _field_text(rule: Rule, item: Item) -> str:
    if rule.match_field == "merchant":
        return item.merchant
    if rule.match_field == "counterparty":
        return item.counterparty
    if rule.match_field == "description":
        return item.description
    return f"{item.merchant} | {item.counterparty} | {item.description}"


@dataclass
class CompiledRule:
    rule: Rule
    regex: re.Pattern[str] | None = None

    def matches(self, item: Item) -> bool:
        rule = self.rule
        if rule.amount_min is not None and item.amount_cents < rule.amount_min:
            return False
        if rule.amount_max is not None and item.amount_cents > rule.amount_max:
            return False
        if rule.match_type == "amount_range":
            if not rule.pattern:
                return True
            return rule.pattern.upper() in _field_text(rule, item).upper()
        text = _field_text(rule, item)
        if rule.match_type == "equals":
            if rule.match_field == "any":
                return rule.pattern.upper() in {
                    item.merchant.upper(),
                    item.counterparty.upper(),
                    item.description.upper(),
                }
            return text.strip().upper() == rule.pattern.strip().upper()
        if rule.match_type == "regex":
            return bool(self.regex and self.regex.search(text))
        return rule.pattern.upper() in text.upper()

    def describe(self) -> str:
        rule = self.rule
        label = {"contains": "contains", "equals": "equals", "regex": "matches"}.get(
            rule.match_type, "amount in range"
        )
        pattern = rule.pattern
        if rule.created_from == "seed" and rule.match_type == "regex":
            pattern = re.sub(r"\(\?<?!\[\\w\]\)", "", pattern).replace("\\", "")
        return f"rule #{rule.id}: {rule.match_field} {label} {pattern}".strip()


def compile_rule(rule: Rule) -> CompiledRule:
    regex = None
    if rule.match_type == "regex":
        try:
            regex = re.compile(rule.pattern, re.IGNORECASE)
        except re.error:
            regex = None
    return CompiledRule(rule=rule, regex=regex)


@dataclass
class Categorizer:
    categories: dict[int, Category]
    user_rules: list[CompiledRule]
    seed_rules: list[CompiledRule]
    learned: dict[str, tuple[int, float, int]]  # merchant -> (category, share, votes)
    own_terms: list[str] = field(default_factory=list)
    hits: Counter[int] = field(default_factory=Counter)

    @classmethod
    def from_session(cls, session: Session) -> Categorizer:
        categories = {c.id: c for c in session.exec(select(Category)).all() if c.id is not None}
        rules = session.exec(select(Rule).order_by(col(Rule.priority), col(Rule.id))).all()
        user = [compile_rule(r) for r in rules if r.created_from != "seed"]
        seed = [compile_rule(r) for r in rules if r.created_from == "seed"]
        return cls(
            categories=categories,
            user_rules=user,
            seed_rules=seed,
            learned=learned_merchant_map(session),
            own_terms=own_account_terms(session),
        )

    def _kind_ok(self, category_id: int, amount_cents: int) -> bool:
        category = self.categories.get(category_id)
        if category is None:
            return False
        # An income category never explains money going out.
        return not (category.kind == "income" and amount_cents < 0)

    def _is_transfer_category(self, category_id: int | None) -> bool:
        return bool(category_id and self.categories[category_id].kind == "transfer")

    def transfer_category_id(self) -> int | None:
        for cid, c in self.categories.items():
            if c.kind == "transfer" and c.name == "Own accounts":
                return cid
        return next((cid for cid, c in self.categories.items() if c.kind == "transfer"), None)

    def categorize(self, item: Item) -> Result:
        result = self.classify(item)
        if result.rule_id:
            self.hits[result.rule_id] += 1
        return result

    def looks_like_transfer(self, item: Item) -> bool:
        """True when the item's own text says transfer (own-account term or a transfer rule)."""
        return self.classify(item).is_transfer

    def classify(self, item: Item) -> Result:
        """Run the cascade without counting rule hits."""
        # 1. Transfers between own accounts (counterparty is one of your accounts).
        haystack = f"{item.counterparty} {item.description}".upper()
        compact = re.sub(r"\s", "", haystack)
        for term in self.own_terms:
            if term and (term in haystack or re.sub(r"\s", "", term) in compact):
                return Result(
                    self.transfer_category_id(),
                    "rule",
                    1.0,
                    f"transfer: counterparty matches own account '{term.title()}'",
                    True,
                )
        # 2. User rules by priority.
        for compiled in self.user_rules:
            if compiled.matches(item) and self._kind_ok(
                compiled.rule.category_id, item.amount_cents
            ):
                cid = compiled.rule.category_id
                return Result(
                    cid,
                    "rule",
                    USER_RULE_CONFIDENCE,
                    compiled.describe(),
                    self._is_transfer_category(cid),
                    compiled.rule.id,
                )
        # 3. Learned merchant map.
        learned = self.learned.get(item.merchant)
        if learned and self._kind_ok(learned[0], item.amount_cents):
            cid, share, votes = learned
            return Result(
                cid,
                "learned",
                round(share, 2),
                f"learned: {votes} earlier correction(s) for {item.merchant}",
                self._is_transfer_category(cid),
            )
        # 4. Seed rules.
        for compiled in self.seed_rules:
            if compiled.matches(item) and self._kind_ok(
                compiled.rule.category_id, item.amount_cents
            ):
                cid = compiled.rule.category_id
                return Result(
                    cid,
                    "rule",
                    SEED_RULE_CONFIDENCE,
                    compiled.describe(),
                    self._is_transfer_category(cid),
                    compiled.rule.id,
                )
        return Result(None, "none", 0.0, "no rule matched")

    def flush_hits(self, session: Session) -> None:
        if not self.hits:
            return
        for rule_id, count in self.hits.items():
            rule = session.get(Rule, rule_id)
            if rule is not None:
                rule.hit_count += count
                session.add(rule)
        self.hits.clear()


def learned_merchant_map(session: Session) -> dict[str, tuple[int, float, int]]:
    rows = session.exec(
        select(Transaction.merchant_normalized, Transaction.category_id).where(
            Transaction.category_source == "manual", col(Transaction.category_id).is_not(None)
        )
    ).all()
    votes: dict[str, Counter[int]] = defaultdict(Counter)
    for merchant, category_id in rows:
        if merchant and category_id is not None:
            votes[merchant][category_id] += 1
    result = {}
    for merchant, counter in votes.items():
        category_id, count = counter.most_common(1)[0]
        total = sum(counter.values())
        result[merchant] = (category_id, count / total, total)
    return result


def own_account_terms(session: Session) -> list[str]:
    terms: list[str] = []
    for account in session.exec(select(Account)).all():
        terms.extend(t.upper() for t in account.match_terms if t.strip())
    prefs = get_preferences(session)
    terms.extend(str(t).upper() for t in prefs.get("own_account_terms", []) if str(t).strip())
    # Longer terms first; ignore very short ones (too many false positives).
    return sorted({t for t in terms if len(t) >= 4}, key=len, reverse=True)


def find_opposite_transfers(
    session: Session,
    account_id: int | None,
    items: list[Item],
    engine: Categorizer,
    days: int = 3,
) -> dict[int, Transaction]:
    """Index of items that have an opposite amount in another account within ``days``.

    Amount and date alone are not enough (a refund on one account and a purchase on
    another can line up by chance), so at least one side must also look like a
    transfer by its text: an own-account term or a rule pointing to a transfer category.
    """
    dated = [(i, it) for i, it in enumerate(items) if it.booked_on is not None]
    if not dated:
        return {}
    start = min(it.booked_on for _, it in dated if it.booked_on) - timedelta(days=days)
    end = max(it.booked_on for _, it in dated if it.booked_on) + timedelta(days=days)
    query = select(Transaction).where(Transaction.booked_on >= start, Transaction.booked_on <= end)
    if account_id is not None:
        query = query.where(Transaction.account_id != account_id)
    candidates: dict[int, list[Transaction]] = defaultdict(list)
    for tx in session.exec(query).all():
        candidates[tx.amount_cents].append(tx)
    matches: dict[int, Transaction] = {}
    used: set[int] = set()
    for index, item in dated:
        assert item.booked_on is not None
        item_evidence = engine.looks_like_transfer(item)
        for tx in candidates.get(-item.amount_cents, []):
            if tx.id in used or tx.category_source == "manual" and not tx.is_transfer:
                continue
            if abs((tx.booked_on - item.booked_on).days) > days:
                continue
            if item_evidence or _tx_looks_like_transfer(engine, tx):
                matches[index] = tx
                used.add(tx.id or 0)
                break
    return matches


def _tx_looks_like_transfer(engine: Categorizer, tx: Transaction) -> bool:
    if tx.category_source == "manual":
        return tx.is_transfer
    return engine.looks_like_transfer(
        Item(tx.merchant_normalized, tx.counterparty_raw, tx.description, tx.amount_cents)
    )


def recategorize_all(session: Session, include_learned: bool = True) -> int:
    """Re-run the cascade on every non-manual transaction. Returns the number changed."""
    engine = Categorizer.from_session(session)
    # Hit counts are rebuilt from scratch so re-running doesn't inflate them.
    for rule in session.exec(select(Rule)).all():
        rule.hit_count = 0
        session.add(rule)
    changed = 0
    for tx in session.exec(select(Transaction).where(Transaction.category_source != "manual")):
        if tx.is_transfer and tx.category_detail.startswith("transfer: opposite"):
            continue
        result = engine.categorize(
            Item(tx.merchant_normalized, tx.counterparty_raw, tx.description, tx.amount_cents)
        )
        if result.source == "learned" and not include_learned:
            continue
        if (tx.category_id, tx.category_source, tx.is_transfer) != (
            result.category_id,
            result.source,
            result.is_transfer,
        ):
            changed += 1
        tx.category_id = result.category_id
        tx.category_source = result.source
        tx.confidence = result.confidence
        tx.category_detail = result.detail
        tx.is_transfer = result.is_transfer
        session.add(tx)
    engine.flush_hits(session)
    session.commit()
    return changed
