"""Parse bank CSV exports into one common transaction table.

Every importer produces a DataFrame with the columns in ``COLUMNS``. The
generic importer below handles most German, Finnish and English bank exports:
semicolon, comma or tab separators, ``1.234,56`` / ``1,234.56`` / ``+12,34``
amounts, ``DD.MM.YYYY``, ``YYYY/MM/DD`` or ISO dates, UTF-8 or Windows-1252
encoding, and extra lines above the header row.
"""

from __future__ import annotations

import csv
import io
import re

import pandas as pd

COLUMNS = ["date", "amount", "payee", "description", "account"]

# Header names we recognise, in order of preference (lower-case). For payee
# and description, later matches fill in rows where earlier ones are empty.
COLUMN_SYNONYMS = {
    "date": [
        "buchungstag",
        "buchungsdatum",
        "buchung",
        "datum",
        "kirjauspäivä",  # fi: OP, Nordea, S-Pankki
        "kirjauspvm",
        "päivämäärä",
        "pvm",  # fi: Danske Bank
        "date",
        "booking date",
        "transaction date",
        "valutadatum",
        "wertstellung",
        "arvopäivä",
        "maksupäivä",
    ],
    "amount": [
        "betrag",
        "betrag (eur)",
        "betrag (€)",
        "betrag in eur",
        "umsatz",
        "umsatz in eur",
        "määrä euroa",  # fi: OP
        "määrä eur",
        "määrä",  # fi: Nordea, Danske Bank
        "summa",  # fi: S-Pankki
        "amount",
        "amount (eur)",
    ],
    "payee": [
        "beguenstigter/zahlungspflichtiger",
        "begünstigter/zahlungspflichtiger",
        "name zahlungsbeteiligter",
        "zahlungsempfänger*in",
        "zahlungsempfänger",
        "empfänger",
        "auftraggeber/empfänger",
        "auftraggeber / begünstigter",
        "saaja/maksaja",  # fi: OP, Danske Bank
        "nimi",  # fi: Nordea
        "saajan nimi",  # fi: S-Pankki (recipient only, see PAYER_SYNONYMS)
        "maksunsaaja",
        "saaja",
        "payee",
        "counterparty",
        "name",
    ],
    "description": [
        "verwendungszweck",
        "buchungstext",
        "beschreibung",
        "viesti",  # fi: message
        "otsikko",  # fi: Nordea title
        "selitys",  # fi: OP transaction type, e.g. "KORTTIOSTO"
        "tapahtumalaji",  # fi: S-Pankki transaction type
        "tapahtuma",
        "laji",
        "description",
        "memo",
        "reference",
        "purpose",
    ],
}

# Some banks (S-Pankki) have separate recipient and payer columns. For incoming
# money the recipient is you, so the counterparty is in the payer column.
RECIPIENT_ONLY = {"saajan nimi", "maksunsaaja", "saaja"}
PAYER_SYNONYMS = ["maksajan nimi", "maksaja"]


class ImportError_(ValueError):
    """Raised when a file can't be understood as a bank export."""


def parse_amount(value) -> float:
    """Parse ``-1.234,56``, ``1,234.56``, ``+12,34``, ``12,5 €`` and similar to a float."""
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().replace(" ", "").replace(" ", "").replace("−", "-")
    text = re.sub(r"[€$£]|EUR|USD", "", text, flags=re.IGNORECASE)
    negative = text.startswith("-") or text.endswith("-") or (text.startswith("(") and text.endswith(")"))
    text = text.strip("()+-")
    if "," in text and "." in text:
        # Whichever separator comes last is the decimal separator.
        if text.rfind(",") > text.rfind("."):
            text = text.replace(".", "").replace(",", ".")
        else:
            text = text.replace(",", "")
    elif "," in text:
        text = text.replace(",", ".")
    elif text.count(".") > 1:
        text = text.replace(".", "")
    number = float(text)
    return -number if negative else number


def _decode(raw: bytes) -> str:
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1")


def _normalise(headers: list[str]) -> list[str]:
    return [h.strip().strip('"').lower() for h in headers]


def _find_columns(headers: list[str], synonyms: list[str]) -> list[int]:
    """Positions of all matching columns, in order of preference."""
    lowered = _normalise(headers)
    return [lowered.index(s) for s in synonyms if s in lowered]


def _find_header(lines: list[str]) -> tuple[int, str]:
    """Return the index of the header line and its delimiter."""
    for index, line in enumerate(lines[:30]):
        delimiter = max([";", ",", "\t"], key=line.count)
        cells = next(csv.reader([line], delimiter=delimiter), [])
        if _find_columns(cells, COLUMN_SYNONYMS["date"]) and _find_columns(
            cells, COLUMN_SYNONYMS["amount"]
        ):
            return index, delimiter
    raise ImportError_(
        "Couldn't find a header row with a date and an amount column. Supported column "
        "names include 'Buchungstag'/'Kirjauspäivä'/'Date' and 'Betrag'/'Määrä'/'Amount'."
    )


def _parse_dates(values: pd.Series) -> pd.Series:
    values = values.astype(str).str.strip()
    if values.str.match(r"^\d{4}[-/.]\d{2}[-/.]\d{2}").all():
        # Year first: ISO (2026-11-03) or Nordea style (2026/11/03).
        return pd.to_datetime(values.str.slice(0, 10).str.replace(r"[/.]", "-", regex=True))
    return pd.to_datetime(values, dayfirst=True, format="mixed")


def parse_csv(raw: bytes, account: str = "") -> pd.DataFrame:
    """Parse a bank CSV export into the common transaction format."""
    lines = _decode(raw).splitlines()
    header_index, delimiter = _find_header(lines)
    table = pd.read_csv(
        io.StringIO("\n".join(lines[header_index:])),
        sep=delimiter,
        dtype=str,
        keep_default_na=False,
        index_col=False,
    )
    headers = list(table.columns)

    def first_filled(field: str) -> pd.Series:
        result = pd.Series([""] * len(table), dtype=str)
        for position in _find_columns(headers, COLUMN_SYNONYMS[field]):
            values = table.iloc[:, position].astype(str).str.strip()
            result = result.where(result != "", values)
        return result

    amounts = first_filled("amount").map(parse_amount)
    payees = first_filled("payee")

    payee_columns = _find_columns(headers, COLUMN_SYNONYMS["payee"])
    payer_columns = _find_columns(headers, PAYER_SYNONYMS)
    if payee_columns and payer_columns and _normalise(headers)[payee_columns[0]] in RECIPIENT_ONLY:
        payers = table.iloc[:, payer_columns[0]].astype(str).str.strip()
        payees = payees.where(~((amounts > 0) & (payers != "")), payers)

    result = pd.DataFrame(
        {
            "date": _parse_dates(first_filled("date")),
            "amount": amounts,
            "payee": payees,
            "description": first_filled("description"),
            "account": account,
        }
    )
    # Some banks put the counterparty only in the description.
    missing_payee = result["payee"] == ""
    result.loc[missing_payee, "payee"] = result.loc[missing_payee, "description"].str.slice(0, 60)
    return result[COLUMNS].reset_index(drop=True)
