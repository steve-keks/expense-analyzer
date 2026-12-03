from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, or_
from sqlmodel import Session, col, select

from ..data import category_index
from ..db import get_session
from ..models import Account, Category, Rule, Transaction

router = APIRouter(prefix="/api/transactions", tags=["transactions"])

SORTABLE = {
    "booked_on": Transaction.booked_on,
    "amount_cents": Transaction.amount_cents,
    "merchant": Transaction.merchant_normalized,
    "confidence": Transaction.confidence,
}


class SearchRequest(BaseModel):
    q: str = ""
    date_from: date | None = None
    date_to: date | None = None
    month: str | None = None  # YYYY-MM
    account_ids: list[int] = []
    category_ids: list[int] = []  # matches the category or any child
    exclude_category_ids: list[int] = []  # top-level ids to leave out
    uncategorized: bool = False
    merchant: str | None = None
    flow: str = "all"  # all | income | expense
    essential: str = "all"  # all | essential | discretionary
    include_transfers: bool = True
    include_excluded: bool = True
    only_transfers: bool = False
    ids: list[int] = []
    sort: str = "booked_on"
    desc: bool = True
    offset: int = 0
    limit: int = 100


def _query(body: SearchRequest, session: Session) -> Any:
    query = select(Transaction)
    if body.ids:
        query = query.where(col(Transaction.id).in_(body.ids))
    if body.q.strip():
        like = f"%{body.q.strip()}%"
        query = query.where(
            or_(
                col(Transaction.merchant_normalized).ilike(like),
                col(Transaction.counterparty_raw).ilike(like),
                col(Transaction.description).ilike(like),
                col(Transaction.note).ilike(like),
            )
        )
    if body.month:
        year, mon = int(body.month[:4]), int(body.month[5:7])
        start = date(year, mon, 1)
        end = date(year + (mon == 12), mon % 12 + 1, 1)
        query = query.where(Transaction.booked_on >= start, Transaction.booked_on < end)
    if body.date_from:
        query = query.where(Transaction.booked_on >= body.date_from)
    if body.date_to:
        query = query.where(Transaction.booked_on <= body.date_to)
    if body.account_ids:
        query = query.where(col(Transaction.account_id).in_(body.account_ids))
    cats = category_index(session)
    if body.category_ids or body.uncategorized:
        wanted = {
            cid
            for cid, c in cats.items()
            if cid in body.category_ids or c.top_id in body.category_ids
        }
        conditions = []
        if wanted:
            conditions.append(col(Transaction.category_id).in_(wanted))
        if body.uncategorized:
            conditions.append(col(Transaction.category_id).is_(None))
        query = query.where(or_(*conditions))
    if body.exclude_category_ids:
        dropped = [cid for cid, c in cats.items() if c.top_id in body.exclude_category_ids]
        query = query.where(
            or_(col(Transaction.category_id).is_(None), ~col(Transaction.category_id).in_(dropped))
        )
    if body.merchant:
        query = query.where(Transaction.merchant_normalized == body.merchant)
    income_ids = [cid for cid, c in cats.items() if c.kind == "income"]
    if body.flow == "income":
        query = query.where(
            or_(
                col(Transaction.category_id).in_(income_ids),
                (col(Transaction.category_id).is_(None)) & (col(Transaction.amount_cents) > 0),
            )
        )
    elif body.flow == "expense":
        query = query.where(
            or_(
                col(Transaction.category_id).is_(None),
                ~col(Transaction.category_id).in_(income_ids),
            )
        )
        query = query.where(
            or_(col(Transaction.category_id).is_not(None), col(Transaction.amount_cents) <= 0)
        )
    if body.essential != "all":
        essential_ids = [cid for cid, c in cats.items() if c.is_essential]
        if body.essential == "essential":
            query = query.where(col(Transaction.category_id).in_(essential_ids))
        else:
            query = query.where(
                or_(
                    ~col(Transaction.category_id).in_(essential_ids),
                    col(Transaction.category_id).is_(None),
                )
            )
    if body.only_transfers:
        query = query.where(col(Transaction.is_transfer).is_(True))
    elif not body.include_transfers:
        query = query.where(col(Transaction.is_transfer).is_(False))
    if not body.include_excluded:
        query = query.where(col(Transaction.is_excluded).is_(False))
    return query


def tx_json(tx: Transaction, accounts: dict[int, str], cats: dict[int, Any]) -> dict[str, Any]:
    info = cats.get(tx.category_id) if tx.category_id is not None else None
    return {
        **tx.model_dump(mode="json", exclude={"fingerprint"}),
        "account_name": accounts.get(tx.account_id, ""),
        "category_path": info.path if info else None,
        "category_color": info.color if info else None,
    }


@router.post("/search")
def search(body: SearchRequest, session: Session = Depends(get_session)) -> dict[str, Any]:
    query = _query(body, session)
    sub = query.subquery()
    total, sums = session.exec(
        select(func.count(), func.coalesce(func.sum(sub.c.amount_cents), 0)).select_from(sub)
    ).one()
    sort_col = SORTABLE.get(body.sort, Transaction.booked_on)
    ordered = query.order_by(
        col(sort_col).desc() if body.desc else col(sort_col).asc(), col(Transaction.id).desc()
    )
    rows = session.exec(ordered.offset(body.offset).limit(min(body.limit, 1000))).all()
    accounts = {a.id: a.name for a in session.exec(select(Account)).all() if a.id}
    cats = category_index(session)
    return {
        "total": total,
        "sum_cents": int(sums or 0),
        "rows": [tx_json(t, accounts, cats) for t in rows],
    }


@router.get("/merchant-count")
def merchant_count(merchant: str, session: Session = Depends(get_session)) -> dict[str, int]:
    count = session.exec(
        select(func.count()).where(Transaction.merchant_normalized == merchant)
    ).one()
    return {"count": count}


class TransactionUpdate(BaseModel):
    category_id: int | None = None
    set_category: bool = False  # true when category_id should be applied (it may be null)
    note: str | None = None
    is_excluded: bool | None = None
    is_transfer: bool | None = None
    apply_to_merchant: bool = False
    create_rule: bool = False


def _set_category(tx: Transaction, category: Category | None) -> None:
    tx.category_id = category.id if category else None
    tx.category_source = "manual" if category else "none"
    tx.confidence = 1.0 if category else 0.0
    tx.category_detail = "set manually" if category else ""
    tx.is_transfer = bool(category and category.kind == "transfer")


def upsert_correction_rule(session: Session, merchant: str, category_id: int) -> Rule:
    rule = session.exec(
        select(Rule).where(
            Rule.match_field == "merchant", Rule.match_type == "equals", Rule.pattern == merchant
        )
    ).first()
    if rule is None:
        rule = Rule(
            priority=100,
            match_field="merchant",
            match_type="equals",
            pattern=merchant,
            category_id=category_id,
            created_from="correction",
        )
    rule.category_id = category_id
    session.add(rule)
    return rule


@router.patch("/{tx_id}")
def update(
    tx_id: int, body: TransactionUpdate, session: Session = Depends(get_session)
) -> dict[str, Any]:
    tx = session.get(Transaction, tx_id)
    if tx is None:
        raise HTTPException(404, "Transaction not found")
    affected = 1
    rule_created = False
    if body.set_category:
        category = session.get(Category, body.category_id) if body.category_id else None
        if body.category_id and category is None:
            raise HTTPException(422, "Unknown category")
        targets = [tx]
        if body.apply_to_merchant and tx.merchant_normalized:
            targets = list(
                session.exec(
                    select(Transaction).where(
                        Transaction.merchant_normalized == tx.merchant_normalized
                    )
                ).all()
            )
        for target in targets:
            _set_category(target, category)
            session.add(target)
        affected = len(targets)
        if body.create_rule and category is not None and tx.merchant_normalized:
            rule = upsert_correction_rule(session, tx.merchant_normalized, category.id or 0)
            rule.hit_count = affected
            rule_created = True
    if body.note is not None:
        tx.note = body.note
    if body.is_excluded is not None:
        tx.is_excluded = body.is_excluded
    if body.is_transfer is not None:
        tx.is_transfer = body.is_transfer
    session.add(tx)
    session.commit()
    return {"affected": affected, "rule_created": rule_created}


class BulkUpdate(BaseModel):
    ids: list[int]
    category_id: int | None = None
    set_category: bool = False
    is_excluded: bool | None = None


@router.post("/bulk")
def bulk(body: BulkUpdate, session: Session = Depends(get_session)) -> dict[str, int]:
    category = session.get(Category, body.category_id) if body.category_id else None
    if body.set_category and body.category_id and category is None:
        raise HTTPException(422, "Unknown category")
    rows = session.exec(select(Transaction).where(col(Transaction.id).in_(body.ids))).all()
    for tx in rows:
        if body.set_category:
            _set_category(tx, category)
        if body.is_excluded is not None:
            tx.is_excluded = body.is_excluded
        session.add(tx)
    session.commit()
    return {"affected": len(rows)}
