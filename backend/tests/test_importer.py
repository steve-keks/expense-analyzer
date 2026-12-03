"""Parser tests against every fixture plus the edge cases from spec section 3."""

from __future__ import annotations

from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.importers.dedup import fingerprints
from app.importers.profiles import ProfileSpec, parse_records, suggest_spec
from app.importers.sniff import SniffError, sniff, sniff_text
from tests.conftest import EXPECTED, fixture_bytes, import_file

FIXTURE_NAMES = sorted(EXPECTED)
LATIN = {"cp1252", "iso-8859-1"}


def parse_fixture(name: str):
    raw = fixture_bytes(name)
    result = sniff(raw)
    spec = suggest_spec(
        result.encoding, result.delimiter, result.skip_rows, result.headers, result.records
    )
    if EXPECTED[name].get("invert_sign"):
        spec.invert_sign = True
    return result, spec, parse_records(result.headers, result.records, spec)


@pytest.mark.parametrize("name", FIXTURE_NAMES)
def test_fixture_sniffing(name: str) -> None:
    result = sniff(fixture_bytes(name))
    expected = EXPECTED[name]
    if expected["encoding"] in LATIN:
        assert result.encoding in LATIN
    else:
        assert result.encoding == expected["encoding"]
    assert result.delimiter == expected["delimiter"]


@pytest.mark.parametrize("name", FIXTURE_NAMES)
def test_fixture_row_count_and_sum(name: str) -> None:
    _, _, outcome = parse_fixture(name)
    assert outcome.errors == []
    assert len(outcome.rows) == EXPECTED[name]["rows"]
    assert sum(r.amount_cents for r in outcome.rows) == EXPECTED[name]["sum_cents"]


@pytest.mark.parametrize("name", FIXTURE_NAMES)
def test_fixture_reimport_adds_nothing(client: TestClient, name: str) -> None:
    invert = EXPECTED[name].get("invert_sign")
    first = import_file(client, name, "Account A", invert=invert)
    assert first["commit"]["rows_new"] == EXPECTED[name]["rows"]
    second = import_file(client, name, "Account A", invert=invert)
    assert second["review"]["rows_new"] == 0
    assert second["review"]["rows_duplicate"] == EXPECTED[name]["rows"]
    assert second["commit"]["rows_new"] == 0


def test_finnish_columns_are_mapped() -> None:
    result, spec, outcome = parse_fixture("fi_op_2026_09.csv")
    assert spec.column_map["date"] == "Kirjauspäivä"
    assert spec.column_map["amount"] == "Määrä EUROA"
    assert spec.column_map["counterparty"] == "Saaja/Maksaja"
    assert spec.column_map["description"] == "Viesti"
    assert spec.column_map["reference"] == "Arkistointitunnus"
    assert spec.decimal_sep == "," and spec.date_format == "%d.%m.%Y"
    assert outcome.rows[0].booked_on.month == 9
    assert any(r.counterparty_raw == "LÄHITAPIOLA KESKINÄINEN" for r in outcome.rows)


def test_preamble_summary_and_quoted_fields() -> None:
    result, spec, outcome = parse_fixture("fi_nordea_preamble.csv")
    assert result.skip_rows == 3  # account number, period, blank line
    assert spec.date_format == "%Y/%m/%d"
    assert outcome.skipped_summary == 2  # "Yhteensä" and "Loppusaldo"
    sofa = next(r for r in outcome.rows if r.counterparty_raw == "IKEA ESPOO")
    assert sofa.amount_cents == -123456  # "-1 234,56" with a non-breaking space
    assert 'Sohva; "Kivik"\nToimitus' in sofa.description  # delimiter + newline in quotes


def test_payer_column_used_for_incoming_money() -> None:
    _, _, outcome = parse_fixture("fi_nordea_preamble.csv")
    salary = next(r for r in outcome.rows if r.amount_cents == 312345)
    assert salary.counterparty_raw == "ACME OY"


def test_credit_card_invert_sign() -> None:
    _, spec, outcome = parse_fixture("credit_card.csv")
    assert spec.invert_sign
    payment = next(r for r in outcome.rows if "PAYMENT" in r.counterparty_raw)
    assert payment.amount_cents == 45000
    assert all(r.amount_cents < 0 for r in outcome.rows if r is not payment)


def test_generic_international() -> None:
    _, spec, outcome = parse_fixture("intl_generic.csv")
    assert spec.delimiter == "," and spec.decimal_sep == "."
    assert spec.date_format == "%Y-%m-%d"
    rent = next(r for r in outcome.rows if "RENT" in r.description)
    assert rent.amount_cents == -134567  # "-1,345.67" quoted with a thousands comma


def test_thousands_separators_inline() -> None:
    text = (
        "Kirjauspäivä;Määrä;Saaja/Maksaja\n"
        "01.02.2026;1.234,56;A\n"
        "02.02.2026;-1 234,56;B\n"
        "03.02.2026;-12,50;C\n"
    )
    result = sniff_text(text)
    spec = suggest_spec("utf-8", result.delimiter, result.skip_rows, result.headers, result.records)
    outcome = parse_records(result.headers, result.records, spec)
    assert [r.amount_cents for r in outcome.rows] == [123456, -123456, -1250]


def test_empty_trailing_rows_and_summary_rows() -> None:
    text = "Date;Amount;Payee\n01.02.2026;-5,00;Kiosk\nSaldo;100,00;\nYhteensä;-5,00;\n;;\n\n\n"
    result = sniff_text(text)
    spec = suggest_spec("utf-8", result.delimiter, result.skip_rows, result.headers, result.records)
    outcome = parse_records(result.headers, result.records, spec)
    assert len(outcome.rows) == 1
    assert outcome.errors == []
    assert outcome.skipped_summary == 2


def test_identical_rows_in_one_file_are_both_kept() -> None:
    _, _, outcome = parse_fixture("fi_op_2026_09.csv")
    coffees = [
        r for r in outcome.rows if r.booked_on == date(2026, 9, 14) and r.amount_cents == -450
    ]
    assert len(coffees) == 2
    fps = fingerprints(1, outcome.rows)
    assert len(set(fps)) == len(fps)


def test_overlapping_exports_dedup_and_keep_in_file_duplicates() -> None:
    text = (
        "Date;Amount;Payee\n01.02.2026;-3,50;Cafe\n01.02.2026;-3,50;Cafe\n02.02.2026;-9,90;Shop\n"
    )
    overlap = "Date;Amount;Payee\n01.02.2026;-3,50;Cafe\n01.02.2026;-3,50;Cafe\n"
    spec = ProfileSpec(column_map={"date": "Date", "amount": "Amount", "counterparty": "Payee"})
    a = sniff_text(text)
    b = sniff_text(overlap)
    fa = fingerprints(1, parse_records(a.headers, a.records, spec).rows)
    fb = fingerprints(1, parse_records(b.headers, b.records, spec).rows)
    assert len(set(fa)) == 3
    assert set(fb) <= set(fa)
    assert fingerprints(2, parse_records(b.headers, b.records, spec).rows)[0] not in fa


def test_bad_files_give_clear_errors() -> None:
    with pytest.raises(SniffError, match="empty"):
        sniff(b"   ")
    with pytest.raises(SniffError, match="binary"):
        sniff(b"PK\x03\x04\x00\x00binary")
    with pytest.raises(SniffError):
        sniff(b"just one line of text without columns")


def test_mismatched_date_format_reports_rows() -> None:
    text = "Date;Amount;Payee\n2026-02-01;-3,50;Cafe\n"
    result = sniff_text(text)
    spec = ProfileSpec(
        column_map={"date": "Date", "amount": "Amount", "counterparty": "Payee"},
        date_format="%d.%m.%Y",
    )
    outcome = parse_records(result.headers, result.records, spec)
    assert outcome.rows == []
    assert "doesn't match" in outcome.errors[0]


def test_unknown_csv_mapping_saved_as_profile(client: TestClient) -> None:
    raw = b"Wann|Wert|Wer|Was\n2026-01-05|-12.30|Bakery|Bread\n2026-01-06|-4.00|Kiosk|Paper\n"
    upload = client.post(
        "/api/imports/files", files=[("files", ("odd.csv", raw, "text/csv"))]
    ).json()[0]
    assert upload["matched_profile"] is None
    spec = upload["suggested_spec"]
    spec["column_map"] = {
        "date": "Wann",
        "amount": "Wert",
        "counterparty": "Wer",
        "description": "Was",
    }
    spec["date_format"] = "%Y-%m-%d"
    spec["decimal_sep"] = "."
    preview = client.post(f"/api/imports/files/{upload['token']}/preview", json=spec).json()
    assert preview["ok"] and preview["total_rows"] == 2 and preview["sum_cents"] == -1630
    staged = client.post(
        f"/api/imports/files/{upload['token']}/stage",
        json={"spec": spec, "new_account": {"name": "Wallet"}, "save_profile_name": "Odd bank"},
    )
    assert staged.status_code == 200
    client.post(f"/api/imports/files/{upload['token']}/commit", json={})
    # The same header now matches the saved profile automatically.
    again = client.post(
        "/api/imports/files", files=[("files", ("odd2.csv", raw, "text/csv"))]
    ).json()[0]
    assert again["matched_profile"]["name"] == "Odd bank"
    assert again["suggested_spec"]["column_map"]["date"] == "Wann"


def test_nothing_written_until_commit(client: TestClient) -> None:
    upload = client.post(
        "/api/imports/files",
        files=[("files", ("intl_generic.csv", fixture_bytes("intl_generic.csv"), "text/csv"))],
    ).json()[0]
    client.post(
        f"/api/imports/files/{upload['token']}/stage",
        json={"spec": upload["suggested_spec"], "new_account": {"name": "X"}},
    )
    assert client.get("/api/accounts").json() == []
    assert client.post("/api/transactions/search", json={}).json()["total"] == 0


def test_delete_batch_undoes_import(client: TestClient) -> None:
    result = import_file(client, "intl_generic.csv", "Checking")
    batch_id = result["commit"]["batch_id"]
    assert client.post("/api/transactions/search", json={}).json()["total"] == 28
    deleted = client.delete(f"/api/imports/batches/{batch_id}").json()
    assert deleted["deleted_transactions"] == 28
    assert client.post("/api/transactions/search", json={}).json()["total"] == 0
    assert client.get("/api/imports/batches").json() == []


def test_upload_rejects_non_csv(client: TestClient) -> None:
    result = client.post(
        "/api/imports/files", files=[("files", ("x.xlsx", b"PK\x03\x04", "application/zip"))]
    ).json()
    assert "only .csv" in result[0]["error"]
