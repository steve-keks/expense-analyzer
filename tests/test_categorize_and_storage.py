from pathlib import Path

import pandas as pd
import pytest

from expense_analyzer import storage
from expense_analyzer.categorize import Categorizer, payee_key

RULES = Path(__file__).resolve().parent.parent / "config" / "categories.yaml"


@pytest.fixture
def conn(tmp_path):
    return storage.connect(tmp_path / "test.db")


def transactions(*rows):
    return pd.DataFrame(
        [
            {"date": pd.Timestamp(d), "amount": a, "payee": p, "description": desc, "account": "Giro"}
            for d, p, desc, a in rows
        ]
    )


def test_rules_from_yaml():
    categorizer = Categorizer.from_yaml(RULES)
    assert categorizer.categorize("REWE Markt GmbH", "Kartenzahlung", -20) == ("Groceries", "rule")
    assert categorizer.categorize("Arbeitgeber GmbH", "Gehalt 11/2026", 3000) == ("Income", "rule")
    assert categorizer.categorize("Hans Müller", "Geschenk", -30) == ("Uncategorized", "fallback")
    assert categorizer.categorize("Hans Müller", "Rückzahlung", 30) == ("Other Income", "fallback")
    # Word boundaries: "total" must not match "Totalschaden", "rent" not "Parent".
    assert categorizer.categorize("Gutachter", "Totalschaden", -100)[0] == "Uncategorized"


@pytest.mark.parametrize(
    "payee, description, amount, expected",
    [
        ("K-Citymarket Espoo", "Korttiosto", -54.20, "Groceries"),
        ("S-MARKET KALLIO", "Korttiosto", -12.10, "Groceries"),
        ("Työnantaja Oy", "PALKKA 11/2026", 3100.0, "Income"),
        ("Asunto Oy Koivukuja", "Yhtiövastike", -320.0, "Rent & Housing"),
        ("Helen Oy", "Sähkölasku", -64.0, "Utilities"),
        ("Ravintola Savoy", "Korttiosto", -48.0, "Dining Out"),
        ("HSL", "Kausilippu", -64.70, "Transport"),
        ("Neste Kamppi", "Polttoaine", -70.0, "Transport"),
        ("Yliopiston Apteekki", "Korttiosto", -18.0, "Health"),
        ("LähiTapiola", "Kotivakuutus", -25.0, "Insurance"),
        ("Otto-automaatti Kamppi", "Käteisnosto", -60.0, "Cash"),
        ("OTTO GmbH", "Bestellung", -40.0, "Shopping"),
    ],
)
def test_finnish_rules(payee, description, amount, expected):
    categorizer = Categorizer.from_yaml(RULES)
    assert categorizer.categorize(payee, description, amount)[0] == expected


@pytest.mark.parametrize(
    "payee, description",
    [
        ("Max Mustermann", "Umbuchung auf Tagesgeld"),
        ("Matti Meikäläinen", "Viesti: My transfer"),
        ("Matti Meikäläinen", "Siirto omalle tilille"),
        ("Matti Meikäläinen", "Omien tilien välinen siirto"),
    ],
)
def test_transfers_rule_and_exclusion(payee, description):
    categorizer = Categorizer.from_yaml(RULES)
    assert categorizer.categorize(payee, description, -500)[0] == "Transfers"
    assert categorizer.excluded == ["Transfers"]
    assert "Transfers" in categorizer.categories


def test_payee_key_ignores_numbers_and_case():
    assert payee_key("REWE Markt 1234") == payee_key("Rewe Markt 5678") == "rewe markt"


def test_import_skips_duplicates_but_keeps_identical_rows_in_one_file(conn):
    categorizer = Categorizer.from_yaml(RULES)
    df = transactions(
        ("2026-11-03", "Café Luna", "Kaffee", -3.5),
        ("2026-11-03", "Café Luna", "Kaffee", -3.5),
    )
    assert storage.add_transactions(conn, df, categorizer) == (2, 0)
    assert storage.add_transactions(conn, df, categorizer) == (0, 2)


def test_manual_change_is_learned_for_same_payee(conn):
    categorizer = Categorizer.from_yaml(RULES)
    storage.add_transactions(
        conn,
        transactions(
            ("2026-10-03", "Hans Meier", "Geschenk", -30.0),
            ("2026-11-03", "Hans Meier", "Geschenk", -25.0),
            ("2026-11-04", "REWE Markt", "Einkauf", -12.0),
        ),
        categorizer,
    )
    df = storage.load_transactions(conn)
    first = df[df["date"] == "2026-10-03"]["id"].item()

    changed = storage.set_category(conn, first, "Gifts", remember_payee=True)

    df = storage.load_transactions(conn).set_index("date")
    assert changed == 1
    assert df.loc["2026-10-03", ["category", "source"]].tolist() == ["Gifts", "manual"]
    assert df.loc["2026-11-03", ["category", "source"]].tolist() == ["Gifts", "learned"]
    assert df.loc["2026-11-04", "category"] == "Groceries"

    # Future imports from the same payee get the learned category.
    learned = Categorizer.from_yaml(RULES, learned=storage.learned_rules(conn))
    assert learned.categorize("HANS MEIER", "Geschenk", -10) == ("Gifts", "learned")


def test_change_without_remember_only_touches_one_row(conn):
    categorizer = Categorizer.from_yaml(RULES)
    storage.add_transactions(
        conn,
        transactions(("2026-10-03", "Hans Meier", "a", -1.0), ("2026-11-03", "Hans Meier", "b", -2.0)),
        categorizer,
    )
    tx_id = storage.load_transactions(conn)["id"].iloc[0]
    assert storage.set_category(conn, tx_id, "Gifts", remember_payee=False) == 0
    assert storage.learned_rules(conn) == {}


def test_budgets_replace_and_drop_empty(conn):
    storage.set_budgets(conn, {"Groceries": 400, "Dining Out": 150})
    storage.set_budgets(conn, {"Groceries": 450, "Dining Out": 0, "Transport": None})
    assert storage.budgets(conn) == {"Groceries": 450.0}


def test_recategorize_keeps_manual_choices(conn):
    categorizer = Categorizer.from_yaml(RULES)
    storage.add_transactions(conn, transactions(("2026-11-01", "REWE", "x", -5.0)), categorizer)
    tx_id = storage.load_transactions(conn)["id"].item()
    storage.set_category(conn, tx_id, "Party", remember_payee=False)
    storage.recategorize(conn, categorizer)
    assert storage.load_transactions(conn)["category"].item() == "Party"
