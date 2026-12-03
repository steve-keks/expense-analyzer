"""Bank profiles: column mapping + parsing options, and row parsing with a profile."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import date

from pydantic import BaseModel, Field

from .normalize import (
    ParseError,
    detect_date_format,
    detect_decimal_sep,
    normalize_merchant,
    parse_amount_cents,
    parse_date,
)

FIELDS = [
    "date",
    "amount",
    "debit",
    "credit",
    "counterparty",
    "payer",
    "description",
    "reference",
    "currency",
    "balance",
]

SYNONYMS: dict[str, list[str]] = {
    "date": [
        "kirjauspäivä",
        "kirjauspvm",
        "kirjauspaiva",
        "tapahtumapäivä",
        "päivämäärä",
        "pvm",
        "buchungstag",
        "buchungsdatum",
        "datum",
        "date",
        "booking date",
        "transaction date",
        "posting date",
        "booked",
        "maksupäivä",
        "valutadatum",
        "arvopäivä",
        "value date",
    ],
    "amount": [
        "määrä euroa",
        "määrä eur",
        "määrä",
        "summa",
        "betrag",
        "betrag (eur)",
        "betrag (€)",
        "umsatz",
        "amount",
        "amount (eur)",
        "amount eur",
        "value",
        "sum",
    ],
    "debit": ["debit", "soll", "veloitus", "withdrawal", "money out", "paid out", "ausgang"],
    "credit": ["credit", "haben", "deposit", "money in", "paid in", "eingang"],
    "counterparty": [
        "saaja/maksaja",
        "saajan nimi",
        "nimi",
        "maksunsaaja",
        "saaja",
        "kauppias",
        "beguenstigter/zahlungspflichtiger",
        "begünstigter/zahlungspflichtiger",
        "name zahlungsbeteiligter",
        "zahlungsempfänger",
        "empfänger",
        "auftraggeber/empfänger",
        "payee",
        "counterparty",
        "merchant",
        "name",
        "beneficiary",
        "recipient",
    ],
    "payer": ["maksajan nimi", "maksaja", "payer"],
    "description": [
        "viesti",
        "selitys",
        "otsikko",
        "tapahtumalaji",
        "tapahtuma",
        "verwendungszweck",
        "buchungstext",
        "beschreibung",
        "description",
        "memo",
        "details",
        "purpose",
        "text",
    ],
    "reference": [
        "arkistointitunnus",
        "arkistointitunnus/viite",
        "viite",
        "viitenumero",
        "kirjausviite",
        "referenz",
        "reference",
        "archive id",
        "transaction id",
        "id",
    ],
    "currency": ["valuutta", "währung", "waehrung", "currency", "ccy"],
    "balance": ["saldo", "kontostand", "balance", "running balance"],
}

SUMMARY_WORDS = re.compile(
    r"\b(saldo|yhteensä|yhteensa|summa yhteensä|kontostand|summe|total|loppusaldo|alkusaldo|"
    r"opening balance|closing balance|endsaldo|anfangssaldo)\b",
    re.IGNORECASE,
)


def header_signature(headers: list[str]) -> str:
    joined = "|".join(h.strip().lower() for h in headers)
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()


class ProfileSpec(BaseModel):
    """Everything needed to parse one bank's export."""

    encoding: str = "utf-8"
    delimiter: str = ";"
    skip_rows: int = 0
    column_map: dict[str, str | None] = Field(default_factory=dict)
    date_format: str = "%d.%m.%Y"
    decimal_sep: str = ","
    invert_sign: bool = False


def suggest_mapping(headers: list[str]) -> dict[str, str | None]:
    lowered = [h.strip().lower() for h in headers]
    mapping: dict[str, str | None] = {}
    used: set[int] = set()
    for field_name in FIELDS:
        mapping[field_name] = None
        for synonym in SYNONYMS[field_name]:
            if synonym in lowered and lowered.index(synonym) not in used:
                index = lowered.index(synonym)
                mapping[field_name] = headers[index]
                used.add(index)
                break
    if mapping["amount"]:
        mapping["debit"] = mapping["credit"] = None
    return mapping


def suggest_spec(
    encoding: str, delimiter: str, skip_rows: int, headers: list[str], records: list[list[str]]
) -> ProfileSpec:
    mapping = suggest_mapping(headers)
    column = {h: i for i, h in enumerate(headers)}

    def samples(field_name: str) -> list[str]:
        header = mapping.get(field_name)
        if not header:
            return []
        i = column[header]
        return [r[i] for r in records[:200] if len(r) > i and r[i].strip()]

    date_samples = [s for s in samples("date") if re.search(r"\d", s)]
    # Ignore summary rows when guessing the date format.
    date_format = (
        detect_date_format([s for s in date_samples if re.match(r"^\s*\d", s)]) or "%d.%m.%Y"
    )
    amount_samples = samples("amount") + samples("debit") + samples("credit")
    return ProfileSpec(
        encoding=encoding,
        delimiter=delimiter,
        skip_rows=skip_rows,
        column_map=mapping,
        date_format=date_format,
        decimal_sep=detect_decimal_sep(amount_samples),
        invert_sign=False,
    )


@dataclass
class ParsedRow:
    row_number: int  # 1-based record number after the header
    booked_on: date
    amount_cents: int
    counterparty_raw: str
    description: str
    reference: str
    currency: str
    balance_cents: int | None
    merchant_normalized: str


@dataclass
class ParseOutcome:
    rows: list[ParsedRow] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    skipped_summary: int = 0
    skipped_empty: int = 0


def validate_spec(spec: ProfileSpec, headers: list[str]) -> list[str]:
    problems = []
    cmap = spec.column_map
    if not cmap.get("date"):
        problems.append("Map a column to 'date'.")
    if not cmap.get("amount") and not (cmap.get("debit") or cmap.get("credit")):
        problems.append("Map a column to 'amount', or to 'debit' and/or 'credit'.")
    if not (cmap.get("counterparty") or cmap.get("description")):
        problems.append("Map at least one of 'counterparty' or 'description'.")
    for field_name, header in cmap.items():
        if header and header not in headers:
            problems.append(f"Column '{header}' (for {field_name}) is not in this file.")
    return problems


def parse_records(headers: list[str], records: list[list[str]], spec: ProfileSpec) -> ParseOutcome:
    problems = validate_spec(spec, headers)
    if problems:
        raise ParseError(" ".join(problems))
    column = {h: i for i, h in enumerate(headers)}
    cmap = spec.column_map

    def cell(record: list[str], field_name: str) -> str:
        header = cmap.get(field_name)
        if not header:
            return ""
        i = column[header]
        return record[i].strip() if i < len(record) else ""

    outcome = ParseOutcome()
    for number, record in enumerate(records, start=1):
        if not any(c.strip() for c in record):
            outcome.skipped_empty += 1
            continue
        raw_date = cell(record, "date")
        try:
            booked_on = parse_date(raw_date, spec.date_format)
        except ParseError:
            joined = " ".join(record)
            if not raw_date or SUMMARY_WORDS.search(joined):
                outcome.skipped_summary += 1
            else:
                outcome.errors.append(
                    f"Row {number}: date '{raw_date}' doesn't match format {spec.date_format}."
                )
            continue
        try:
            if cmap.get("amount"):
                amount = parse_amount_cents(cell(record, "amount"), spec.decimal_sep)
            else:
                debit_raw, credit_raw = cell(record, "debit"), cell(record, "credit")
                debit = abs(parse_amount_cents(debit_raw, spec.decimal_sep)) if debit_raw else 0
                credit = abs(parse_amount_cents(credit_raw, spec.decimal_sep)) if credit_raw else 0
                if not debit_raw and not credit_raw:
                    raise ParseError("no debit or credit value")
                amount = credit - debit
        except ParseError as exc:
            if SUMMARY_WORDS.search(" ".join(record)):
                outcome.skipped_summary += 1
            else:
                outcome.errors.append(f"Row {number}: {exc}.")
            continue
        if spec.invert_sign:
            amount = -amount
        counterparty = cell(record, "counterparty")
        payer = cell(record, "payer")
        if payer and amount > 0:
            counterparty = payer
        description = cell(record, "description")
        balance_raw = cell(record, "balance")
        try:
            balance = parse_amount_cents(balance_raw, spec.decimal_sep) if balance_raw else None
        except ParseError:
            balance = None
        merchant_source = counterparty or description[:60]
        outcome.rows.append(
            ParsedRow(
                row_number=number,
                booked_on=booked_on,
                amount_cents=amount,
                counterparty_raw=counterparty,
                description=description,
                reference=cell(record, "reference"),
                currency=(cell(record, "currency") or "EUR").upper(),
                balance_cents=balance,
                merchant_normalized=normalize_merchant(merchant_source),
            )
        )
    return outcome
