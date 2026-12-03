"""Categories, rules, accounts and bank profiles."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func
from sqlmodel import Session, col, select

from ..categorize.engine import compile_rule, recategorize_all
from ..data import category_index
from ..db import get_session
from ..models import Account, BankProfile, Category, ImportBatch, Rule, Transaction

router = APIRouter(prefix="/api", tags=["catalog"])


# --- categories ----------------------------------------------------------------------


@router.get("/categories")
def list_categories(session: Session = Depends(get_session)) -> list[dict[str, Any]]:
    cats = session.exec(select(Category).order_by(col(Category.id))).all()
    counts = dict(
        session.exec(
            select(Transaction.category_id, func.count()).group_by(col(Transaction.category_id))
        ).all()
    )
    index = category_index(session)
    return [
        {
            **c.model_dump(),
            "path": index[c.id].path if c.id in index else c.name,
            "transaction_count": counts.get(c.id, 0),
        }
        for c in cats
    ]


class CategoryIn(BaseModel):
    name: str
    parent_id: int | None = None
    kind: str | None = None
    color: str | None = None
    icon: str | None = None
    is_essential: bool | None = None
    monthly_budget_cents: int | None = None


@router.post("/categories")
def create_category(body: CategoryIn, session: Session = Depends(get_session)) -> Category:
    parent = session.get(Category, body.parent_id) if body.parent_id else None
    if body.parent_id and parent is None:
        raise HTTPException(422, "Unknown parent category")
    if parent is not None and parent.parent_id is not None:
        raise HTTPException(422, "Categories have two levels: pick a top-level parent.")
    category = Category(
        name=body.name.strip(),
        parent_id=body.parent_id,
        kind=body.kind or (parent.kind if parent else "expense"),
        color=body.color or (parent.color if parent else "#64748b"),
        icon=body.icon or (parent.icon if parent else "circle"),
        is_essential=body.is_essential
        if body.is_essential is not None
        else bool(parent and parent.is_essential),
        monthly_budget_cents=body.monthly_budget_cents,
    )
    if not category.name:
        raise HTTPException(422, "Name is required")
    session.add(category)
    session.commit()
    session.refresh(category)
    return category


class CategoryPatch(BaseModel):
    name: str | None = None
    parent_id: int | None = None
    set_parent: bool = False
    color: str | None = None
    icon: str | None = None
    is_essential: bool | None = None
    monthly_budget_cents: int | None = None
    set_budget: bool = False
    kind: str | None = None


@router.patch("/categories/{category_id}")
def update_category(
    category_id: int, body: CategoryPatch, session: Session = Depends(get_session)
) -> Category:
    category = session.get(Category, category_id)
    if category is None:
        raise HTTPException(404, "Category not found")
    if body.name is not None:
        category.name = body.name.strip() or category.name
    if body.set_parent:
        if body.parent_id == category_id:
            raise HTTPException(422, "A category can't be its own parent")
        children = session.exec(select(Category).where(Category.parent_id == category_id)).all()
        if body.parent_id is not None and children:
            raise HTTPException(422, "Move or merge its subcategories first (two levels max).")
        parent = session.get(Category, body.parent_id) if body.parent_id else None
        if parent is not None and parent.parent_id is not None:
            raise HTTPException(422, "Pick a top-level parent.")
        category.parent_id = body.parent_id
    if body.color is not None:
        category.color = body.color
        for child in session.exec(select(Category).where(Category.parent_id == category_id)):
            child.color = body.color
            session.add(child)
    if body.icon is not None:
        category.icon = body.icon
    if body.is_essential is not None:
        category.is_essential = body.is_essential
        if category.parent_id is None:
            for child in session.exec(select(Category).where(Category.parent_id == category_id)):
                child.is_essential = body.is_essential
                session.add(child)
    if body.kind is not None:
        category.kind = body.kind
    if body.set_budget:
        category.monthly_budget_cents = body.monthly_budget_cents
    session.add(category)
    session.commit()
    session.refresh(category)
    return category


class MergeRequest(BaseModel):
    source_id: int
    target_id: int


@router.post("/categories/merge")
def merge_categories(body: MergeRequest, session: Session = Depends(get_session)) -> dict[str, int]:
    """Move all transactions, rules and subcategories of ``source`` into ``target``."""
    source, target = session.get(Category, body.source_id), session.get(Category, body.target_id)
    if source is None or target is None or source.id == target.id:
        raise HTTPException(422, "Pick two different categories")
    moved = 0
    for tx in session.exec(select(Transaction).where(Transaction.category_id == source.id)):
        tx.category_id = target.id
        session.add(tx)
        moved += 1
    for rule in session.exec(select(Rule).where(Rule.category_id == source.id)):
        rule.category_id = target.id or 0
        session.add(rule)
    for child in session.exec(select(Category).where(Category.parent_id == source.id)):
        if target.parent_id is None:
            child.parent_id = target.id
            session.add(child)
        else:  # merging a top-level into a subcategory: fold children in as well
            for tx in session.exec(select(Transaction).where(Transaction.category_id == child.id)):
                tx.category_id = target.id
                session.add(tx)
                moved += 1
            for rule in session.exec(select(Rule).where(Rule.category_id == child.id)):
                rule.category_id = target.id or 0
                session.add(rule)
            session.flush()
            session.delete(child)
    session.flush()
    session.delete(source)
    session.commit()
    return {"moved_transactions": moved}


@router.delete("/categories/{category_id}")
def delete_category(category_id: int, session: Session = Depends(get_session)) -> dict[str, bool]:
    category = session.get(Category, category_id)
    if category is None:
        raise HTTPException(404, "Category not found")
    used = session.exec(select(func.count()).where(Transaction.category_id == category_id)).one()
    children = session.exec(select(Category).where(Category.parent_id == category_id)).all()
    rules = session.exec(select(func.count()).where(Rule.category_id == category_id)).one()
    if used or children or rules:
        raise HTTPException(422, "This category is in use. Merge it into another category instead.")
    session.delete(category)
    session.commit()
    return {"ok": True}


# --- rules ---------------------------------------------------------------------------


class RuleIn(BaseModel):
    priority: int | None = None
    match_field: str = "merchant"
    match_type: str = "contains"
    pattern: str = ""
    amount_min: int | None = None
    amount_max: int | None = None
    category_id: int


def _validate_rule(rule: Rule) -> None:
    if rule.match_field not in {"merchant", "counterparty", "description", "any"}:
        raise HTTPException(422, "match_field must be merchant, counterparty, description or any")
    if rule.match_type not in {"contains", "equals", "regex", "amount_range"}:
        raise HTTPException(422, "match_type must be contains, equals, regex or amount_range")
    if rule.match_type != "amount_range" and not rule.pattern.strip():
        raise HTTPException(422, "Pattern is required")
    if rule.match_type == "regex" and compile_rule(rule).regex is None:
        raise HTTPException(422, "Invalid regular expression")


@router.get("/rules")
def list_rules(
    source: str = "all", session: Session = Depends(get_session)
) -> list[dict[str, Any]]:
    query = select(Rule).order_by(col(Rule.priority), col(Rule.id))
    if source == "user":
        query = query.where(Rule.created_from != "seed")
    elif source == "seed":
        query = query.where(Rule.created_from == "seed")
    index = category_index(session)
    return [
        {
            **r.model_dump(),
            "category_path": index[r.category_id].path if r.category_id in index else "?",
            "category_color": index[r.category_id].color if r.category_id in index else None,
            "description": compile_rule(r).describe(),
        }
        for r in session.exec(query).all()
    ]


@router.post("/rules")
def create_rule(body: RuleIn, session: Session = Depends(get_session)) -> Rule:
    if session.get(Category, body.category_id) is None:
        raise HTTPException(422, "Unknown category")
    lowest = session.exec(select(func.min(Rule.priority)).where(Rule.created_from != "seed")).one()
    rule = Rule(
        **body.model_dump(exclude={"priority"}),
        created_from="user",
        priority=body.priority if body.priority is not None else max(1, (lowest or 101) - 1),
    )
    _validate_rule(rule)
    session.add(rule)
    session.commit()
    session.refresh(rule)
    return rule


@router.patch("/rules/{rule_id}")
def update_rule(rule_id: int, body: RuleIn, session: Session = Depends(get_session)) -> Rule:
    rule = session.get(Rule, rule_id)
    if rule is None:
        raise HTTPException(404, "Rule not found")
    for key, value in body.model_dump(exclude_unset=True).items():
        setattr(rule, key, value)
    _validate_rule(rule)
    session.add(rule)
    session.commit()
    session.refresh(rule)
    return rule


@router.delete("/rules/{rule_id}")
def delete_rule(rule_id: int, session: Session = Depends(get_session)) -> dict[str, bool]:
    rule = session.get(Rule, rule_id)
    if rule is None:
        raise HTTPException(404, "Rule not found")
    session.delete(rule)
    session.commit()
    return {"ok": True}


class ReorderRequest(BaseModel):
    ids: list[int]  # user rules in the new order (highest priority first)


@router.post("/rules/reorder")
def reorder_rules(body: ReorderRequest, session: Session = Depends(get_session)) -> dict[str, bool]:
    for position, rule_id in enumerate(body.ids):
        rule = session.get(Rule, rule_id)
        if rule is not None and rule.created_from != "seed":
            rule.priority = 10 + position
            session.add(rule)
    session.commit()
    return {"ok": True}


@router.post("/rules/recategorize")
def recategorize(session: Session = Depends(get_session)) -> dict[str, int]:
    """Re-run the cascade on all transactions. Manual categories are never overwritten."""
    return {"changed": recategorize_all(session)}


# --- accounts and profiles -----------------------------------------------------------


@router.get("/accounts")
def list_accounts(session: Session = Depends(get_session)) -> list[dict[str, Any]]:
    counts = dict(
        session.exec(
            select(Transaction.account_id, func.count()).group_by(col(Transaction.account_id))
        ).all()
    )
    return [
        {**a.model_dump(), "transaction_count": counts.get(a.id or 0, 0)}
        for a in session.exec(select(Account).order_by(col(Account.name))).all()
    ]


class AccountIn(BaseModel):
    name: str | None = None
    type: str | None = None
    iban_masked: str | None = None
    match_terms: list[str] | None = None


@router.post("/accounts")
def create_account(body: AccountIn, session: Session = Depends(get_session)) -> Account:
    if not body.name or not body.name.strip():
        raise HTTPException(422, "Name is required")
    if session.exec(select(Account).where(Account.name == body.name.strip())).first():
        raise HTTPException(422, "An account with this name exists")
    account = Account(
        name=body.name.strip(),
        type=body.type or "checking",
        iban_masked=body.iban_masked or "",
        match_terms=body.match_terms or [],
    )
    session.add(account)
    session.commit()
    session.refresh(account)
    return account


@router.patch("/accounts/{account_id}")
def update_account(
    account_id: int, body: AccountIn, session: Session = Depends(get_session)
) -> Account:
    account = session.get(Account, account_id)
    if account is None:
        raise HTTPException(404, "Account not found")
    for key, value in body.model_dump(exclude_none=True).items():
        setattr(account, key, value.strip() if isinstance(value, str) else value)
    session.add(account)
    session.commit()
    session.refresh(account)
    return account


@router.delete("/accounts/{account_id}")
def delete_account(account_id: int, session: Session = Depends(get_session)) -> dict[str, bool]:
    account = session.get(Account, account_id)
    if account is None:
        raise HTTPException(404, "Account not found")
    if session.exec(select(ImportBatch).where(ImportBatch.account_id == account_id)).first():
        raise HTTPException(422, "Delete this account's imports first.")
    session.delete(account)
    session.commit()
    return {"ok": True}


@router.get("/profiles")
def list_profiles(session: Session = Depends(get_session)) -> list[BankProfile]:
    return list(session.exec(select(BankProfile).order_by(col(BankProfile.name))).all())


@router.delete("/profiles/{profile_id}")
def delete_profile(profile_id: int, session: Session = Depends(get_session)) -> dict[str, bool]:
    profile = session.get(BankProfile, profile_id)
    if profile is None:
        raise HTTPException(404, "Profile not found")
    for batch in session.exec(select(ImportBatch).where(ImportBatch.profile_id == profile_id)):
        batch.profile_id = None
        session.add(batch)
    session.delete(profile)
    session.commit()
    return {"ok": True}
