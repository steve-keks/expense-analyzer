from __future__ import annotations

from datetime import date

from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.categorize.engine import Categorizer, Item, find_opposite_transfers, recategorize_all
from app.models import Account, Category, ImportBatch, Rule, Transaction
from app.seed import category_paths
from tests.conftest import import_file


def cat_id(session: Session, path: str) -> int:
    return category_paths(session)[path]


def test_seed_taxonomy(session: Session) -> None:
    tops = session.exec(select(Category).where(Category.parent_id == None)).all()  # noqa: E711
    names = {c.name for c in tops}
    assert len(tops) == 23
    assert {"Housing", "Groceries", "Takeaway", "Transfers", "Income", "Other"} <= names
    for top in tops:
        children = session.exec(select(Category).where(Category.parent_id == top.id)).all()
        assert 1 <= len(children) <= 6, top.name
    assert len(session.exec(select(Rule).where(Rule.created_from == "seed")).all()) >= 150


def test_seed_rules_examples(session: Session) -> None:
    engine = Categorizer.from_session(session)
    cases = {
        "K-MARKET KAMPPI": "Groceries > Supermarket",
        "PRISMA ITIS": "Groceries > Supermarket",
        "WOLT": "Takeaway > Food delivery",
        "HSL MOBIILI": "Transport > Public transport",
        "VR": "Transport > Long distance",
        "NESTE": "Car > Fuel",
        "ABC KAMPPI": "Car > Fuel",
        "ALKO": "Groceries > Alcohol",
        "ELISA": "Phone and internet > Mobile",
        "SPOTIFY": "Subscriptions > Music",
        "NETFLIX.COM": "Subscriptions > Streaming video",
    }
    for merchant, path in cases.items():
        result = engine.categorize(Item(merchant, merchant, "", -1000))
        assert result.category_id == cat_id(session, path), merchant
        assert result.source == "rule"
        assert "rule #" in result.detail
    # Short tokens only match whole words.
    assert engine.categorize(Item("VRANA DESIGN", "", "", -1000)).category_id is None


def test_cascade_order_user_rule_beats_learned_and_seed(session: Session) -> None:
    takeaway = cat_id(session, "Takeaway > Food delivery")
    eating = cat_id(session, "Eating out > Restaurants")
    gifts = cat_id(session, "Gifts > Gifts")
    engine = Categorizer.from_session(session)
    assert engine.categorize(Item("WOLT", "", "", -2000)).category_id == takeaway
    # Learned map wins over seed rules.
    engine.learned["WOLT"] = (eating, 1.0, 3)
    result = engine.categorize(Item("WOLT", "", "", -2000))
    assert (result.category_id, result.source) == (eating, "learned")
    # A user rule wins over the learned map.
    session.add(
        Rule(
            priority=5,
            match_field="merchant",
            match_type="equals",
            pattern="WOLT",
            category_id=gifts,
            created_from="user",
        )
    )
    session.commit()
    engine = Categorizer.from_session(session)
    engine.learned["WOLT"] = (eating, 1.0, 3)
    assert engine.categorize(Item("WOLT", "", "", -2000)).category_id == gifts


def test_amount_range_rule(session: Session) -> None:
    furniture = cat_id(session, "Home > Furniture")
    session.add(
        Rule(
            priority=1,
            match_field="merchant",
            match_type="amount_range",
            pattern="PRISMA",
            amount_max=-20000,
            category_id=furniture,
            created_from="user",
        )
    )
    session.commit()
    engine = Categorizer.from_session(session)
    assert engine.categorize(Item("PRISMA", "", "", -45000)).category_id == furniture
    assert engine.categorize(Item("PRISMA", "", "", -4500)).category_id == cat_id(
        session, "Groceries > Supermarket"
    )


def test_income_category_never_used_for_money_out(session: Session) -> None:
    engine = Categorizer.from_session(session)
    result = engine.categorize(Item("VERONPALAUTUS", "", "", -1000))
    assert result.category_id is None


def test_transfer_detection_own_account_and_opposite_amount(
    client: TestClient, session: Session
) -> None:
    import_file(client, "fi_op_2026_09.csv", "Checking")
    import_file(client, "credit_card.csv", "Credit card", invert=True)
    rows = session.exec(select(Transaction)).all()
    payment = next(t for t in rows if "PAYMENT" in t.counterparty_raw)
    bill = next(t for t in rows if t.counterparty_raw == "LUOTTOKORTIN LASKU")
    own = next(t for t in rows if t.counterparty_raw.startswith("OMA SIIRTO"))
    assert payment.is_transfer and bill.is_transfer and own.is_transfer
    # Transfers never count as spending.
    dash = client.post("/api/analytics/dashboard", json={}).json()
    assert all(s["name"] != "Transfers" for s in dash["monthly"]["series"])


def _existing_tx(session: Session, counterparty: str, amount_cents: int, booked_on: date) -> int:
    """Store one transaction in a separate 'Card' account and return the checking account id."""
    card = Account(name="Card", type="credit")
    checking = Account(name="Checking")
    session.add(card)
    session.add(checking)
    session.flush()
    assert card.id is not None and checking.id is not None
    batch = ImportBatch(account_id=card.id, filename="card.csv", file_sha256="x")
    session.add(batch)
    session.flush()
    assert batch.id is not None
    session.add(
        Transaction(
            account_id=card.id,
            batch_id=batch.id,
            fingerprint="card-1",
            booked_on=booked_on,
            amount_cents=amount_cents,
            counterparty_raw=counterparty,
            merchant_normalized=counterparty,
        )
    )
    session.commit()
    return checking.id


def test_opposite_amount_alone_is_not_a_transfer(session: Session) -> None:
    """A purchase on one account and an unrelated refund on another must not pair up."""
    checking = _existing_tx(session, "ZALANDO REFUND", 5000, date(2026, 9, 10))
    engine = Categorizer.from_session(session)
    purchase = Item("K-MARKET", "K-MARKET KAMPPI", "", -5000, checking, date(2026, 9, 9))
    assert find_opposite_transfers(session, checking, [purchase], engine) == {}


def test_opposite_amount_with_transfer_text_on_either_side(session: Session) -> None:
    checking = _existing_tx(session, "PAYMENT THANK YOU", 5000, date(2026, 9, 10))
    engine = Categorizer.from_session(session)
    bill = Item("LUOTTOKORTIN LASKU", "LUOTTOKORTIN LASKU", "", -5000, checking, date(2026, 9, 9))
    assert list(find_opposite_transfers(session, checking, [bill], engine)) == [0]
    # Evidence on the stored side is enough too (a user rule pointing to a transfer category).
    session.add(
        Rule(
            match_field="counterparty",
            match_type="contains",
            pattern="PAYMENT THANK YOU",
            category_id=cat_id(session, "Transfers > Credit card payment"),
            created_from="user",
        )
    )
    session.commit()
    engine = Categorizer.from_session(session)
    plain = Item("ACME", "ACME", "", -5000, checking, date(2026, 9, 9))
    assert list(find_opposite_transfers(session, checking, [plain], engine)) == [0]
    assert not engine.hits  # the evidence check never counts rule hits


def test_manual_category_is_never_overwritten(client: TestClient, session: Session) -> None:
    import_file(client, "fi_op_2026_09.csv", "Checking")
    tx = session.exec(select(Transaction).where(Transaction.merchant_normalized == "WOLT")).first()
    assert tx is not None
    gifts = cat_id(session, "Gifts > Gifts")
    client.patch(f"/api/transactions/{tx.id}", json={"category_id": gifts, "set_category": True})
    recategorize_all(session)
    client.post("/api/rules/recategorize")
    session.expire_all()
    refreshed = session.get(Transaction, tx.id)
    assert refreshed is not None
    assert (refreshed.category_id, refreshed.category_source) == (gifts, "manual")


def test_corrections_reach_80_percent_on_next_import(client: TestClient, session: Session) -> None:
    """Phase 3 done-when: after correcting one import, the next month is >= 80% categorized."""
    first = import_file(client, "fi_op_2026_09.csv", "Checking")
    review = first["review"]
    # Correct every group that wasn't categorized, the way a user would in the review screen.
    other = cat_id(session, "Other > Miscellaneous")
    picks = {
        "PIKKUKAHVILA AURINKO": cat_id(session, "Eating out > Cafés"),
        "KAMPAAMO HELMI": other,
        "TONI VIRTANEN": cat_id(session, "Income > Other income"),
        "TOKMANNI": cat_id(session, "Shopping > Department stores"),
    }
    # Undo the commit and redo it with corrections (simulates correcting in review).
    client.delete(f"/api/imports/batches/{first['commit']['batch_id']}")
    assignments: dict[int, int | None] = {}
    rules = []
    for group in review["groups"]:
        if group["category_id"] is None:
            chosen = picks.get(group["merchant"], other)
            rules.append({"merchant": group["merchant"], "category_id": chosen})
            for tx in group["transactions"]:
                assignments[tx["row"]] = chosen
    import_file(
        client, "fi_op_2026_09.csv", "Checking", assignments=assignments, create_rules=rules
    )
    second = import_file(client, "fi_op_2026_10.csv", "Checking")["review"]
    share = second["rows_categorized"] / second["rows_new"]
    assert share >= 0.8, share
    assert share == 1.0  # every merchant seen before is now known


def test_rule_crud_and_reorder(client: TestClient, session: Session) -> None:
    gifts = cat_id(session, "Gifts > Gifts")
    created = client.post(
        "/api/rules",
        json={
            "match_field": "merchant",
            "match_type": "contains",
            "pattern": "FLOWER",
            "category_id": gifts,
        },
    ).json()
    second = client.post(
        "/api/rules",
        json={
            "match_field": "description",
            "match_type": "regex",
            "pattern": "lahja|gift",
            "category_id": gifts,
        },
    ).json()
    assert (
        client.post(
            "/api/rules", json={"match_type": "regex", "pattern": "(", "category_id": gifts}
        ).status_code
        == 422
    )
    user_rules = client.get("/api/rules?source=user").json()
    assert [r["id"] for r in user_rules][:2] == [second["id"], created["id"]]
    client.post("/api/rules/reorder", json={"ids": [created["id"], second["id"]]})
    assert [r["id"] for r in client.get("/api/rules?source=user").json()] == [
        created["id"],
        second["id"],
    ]
    client.patch(f"/api/rules/{created['id']}", json={"pattern": "FLOWERS", "category_id": gifts})
    assert client.delete(f"/api/rules/{second['id']}").json() == {"ok": True}
    remaining = client.get("/api/rules?source=user").json()
    assert len(remaining) == 1 and remaining[0]["pattern"] == "FLOWERS"


def test_correction_offers_apply_to_all_and_rule(client: TestClient, session: Session) -> None:
    import_file(client, "fi_op_2026_09.csv", "Checking")
    wolt = session.exec(select(Transaction).where(Transaction.merchant_normalized == "WOLT")).all()
    count = client.get("/api/transactions/merchant-count", params={"merchant": "WOLT"}).json()
    assert count["count"] == len(wolt) == 4
    eating = cat_id(session, "Eating out > Restaurants")
    result = client.patch(
        f"/api/transactions/{wolt[0].id}",
        json={
            "category_id": eating,
            "set_category": True,
            "apply_to_merchant": True,
            "create_rule": True,
        },
    ).json()
    assert result == {"affected": 4, "rule_created": True}
    rules = client.get("/api/rules?source=user").json()
    assert rules[0]["pattern"] == "WOLT" and rules[0]["created_from"] == "correction"
    assert rules[0]["hit_count"] == 4
