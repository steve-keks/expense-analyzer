"""Value parsing: amounts to integer cents, dates to ISO, merchant normalization."""

from __future__ import annotations

import re
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

SPACES = re.compile(r"[\s   ']")
CURRENCY = re.compile(r"[€$£]|\bEUR\b|\bUSD\b|\bGBP\b", re.IGNORECASE)


class ParseError(ValueError):
    pass


def parse_amount_cents(text: str, decimal_sep: str = ",") -> int:
    """Parse ``-1 234,56``, ``1.234,56``, ``+12,50``, ``(3.20)`` or ``12,5 €`` into cents.

    ``decimal_sep`` is the profile's decimal separator; the other one is treated as a
    thousands separator. Never uses floats.
    """
    raw = str(text).strip()
    if not raw:
        raise ParseError("empty amount")
    value = CURRENCY.sub("", raw)
    value = SPACES.sub("", value).replace("−", "-")
    negative = False
    if value.startswith("(") and value.endswith(")"):
        negative, value = True, value[1:-1]
    if value.endswith("-"):
        negative, value = True, value[:-1]
    elif value.endswith("+"):
        value = value[:-1]
    if value.startswith("-"):
        negative, value = True, value[1:]
    elif value.startswith("+"):
        value = value[1:]
    if decimal_sep == ",":
        value = value.replace(".", "").replace(",", ".")
    else:
        value = value.replace(",", "")
    if not re.fullmatch(r"\d+(\.\d+)?|\.\d+", value):
        raise ParseError(f"not an amount: {raw!r}")
    try:
        number = Decimal(value)
    except InvalidOperation as exc:  # pragma: no cover - guarded by regex
        raise ParseError(f"not an amount: {raw!r}") from exc
    cents = int((number * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    return -cents if negative else cents


DATE_FORMATS = [
    "%d.%m.%Y",
    "%d.%m.%y",
    "%Y-%m-%d",
    "%Y/%m/%d",
    "%d/%m/%Y",
    "%m/%d/%Y",
    "%Y.%m.%d",
    "%d-%m-%Y",
    "%Y%m%d",
]


def parse_date(text: str, fmt: str) -> date:
    value = str(text).strip()
    if not value:
        raise ParseError("empty date")
    # Drop a trailing time part ("2026-03-01 12:30:00" / "2026-03-01T12:30").
    value = re.split(r"[ T](?=\d{1,2}:)", value)[0].strip()
    try:
        return datetime.strptime(value, fmt).date()
    except ValueError as exc:
        raise ParseError(f"date {text!r} does not match {fmt}") from exc


def detect_date_format(samples: list[str]) -> str | None:
    values = [s.strip() for s in samples if s and s.strip()]
    if not values:
        return None
    candidates = []
    for fmt in DATE_FORMATS:
        try:
            for value in values:
                parse_date(value, fmt)
        except ParseError:
            continue
        candidates.append(fmt)
    if not candidates:
        return None
    # Prefer day-first over month-first when both parse (European default).
    return candidates[0]


def detect_decimal_sep(samples: list[str]) -> str:
    comma = dot = 0
    for sample in samples:
        value = SPACES.sub("", CURRENCY.sub("", str(sample)))
        last_comma, last_dot = value.rfind(","), value.rfind(".")
        if last_comma > last_dot and len(value) - last_comma - 1 in (1, 2):
            comma += 1
        elif last_dot > last_comma and len(value) - last_dot - 1 in (1, 2):
            dot += 1
    return "." if dot > comma else ","


# --- merchant normalization ----------------------------------------------------------

PREFIXES = re.compile(
    r"^(PAYPAL\s*\*|PP\s*\*|KLARNA\s*\*?|SQ\s*\*|SUMUP\s*\*|IZ\s*\*|ZETTLE_?\s*\*?|"
    r"VIPPS\s*\*|MOBILEPAY\s*\*?|CRV\*|GOOGLE\s*\*|APPLE\.COM/BILL\s*|"
    r"KORTTIOSTO\s+|KARTENZAHLUNG\s+|POS\s+|DEBIT\s+CARD\s+PURCHASE\s+|VISA\s+)+"
)
CARD_NUMBERS = re.compile(r"\b[\dX*]{4,}[\dX*\s-]*\d{2,}\b|\b(X{2,}|\*{2,})\d+\b")
CITY_SUFFIX = re.compile(
    r"\s+(HELSINKI|HKI|ESPOO|VANTAA|TAMPERE|TURKU|OULU|JYVASKYLA|JYVÄSKYLÄ|LAHTI|KUOPIO|"
    r"PORI|JOENSUU|LAPPEENRANTA|VAASA|KOTKA|ROVANIEMI|HAMEENLINNA|HÄMEENLINNA|PORVOO|"
    r"KERAVA|SEINAJOKI|SEINÄJOKI|MÜNCHEN|MUENCHEN|MUNICH|BERLIN|HAMBURG|KÖLN|KOELN|"
    r"FRANKFURT|STOCKHOLM|TALLINN|LONDON|DUBLIN|AMSTERDAM|LUXEMBOURG)\b.*$"
)
COUNTRY_SUFFIX = re.compile(r"\s+(FI|FIN|DE|DEU|SE|EE|IE|NL|LU|GB|US)$")
STORE_NUMBERS = re.compile(r"(?<=\s)#?\d+[\d/-]*\b|\s#\d+")
LEGAL_FORMS = re.compile(r"\s+(OYJ|OY|AB|AS|GMBH|AG|LTD|LIMITED|INC|B\.?V\.?|S\.?A\.?|SE|KG)\.?$")


def normalize_merchant(raw: str) -> str:
    """Canonical merchant key: uppercase, without card numbers, payment-provider
    prefixes, store numbers, trailing city names and legal forms.

    ``"PAYPAL *Spotify AB"`` -> ``"SPOTIFY"``; ``"K-Market Kamppi 1234 HELSINKI"`` ->
    ``"K-MARKET KAMPPI"``.
    """
    text = " ".join(str(raw).upper().split())
    if not text:
        return ""
    text = PREFIXES.sub("", text)
    text = re.sub(r"\b\d{1,2}[./]\d{1,2}([./]\d{2,4})?\b", " ", text)  # embedded dates
    text = re.sub(r"\b\d{1,2}:\d{2}\b", " ", text)  # times
    text = CARD_NUMBERS.sub(" ", text)
    text = " ".join(text.split())
    text = CITY_SUFFIX.sub("", text)
    text = STORE_NUMBERS.sub(" ", text)
    text = " ".join(text.split())
    for _ in range(2):
        text = COUNTRY_SUFFIX.sub("", text)
        text = LEGAL_FORMS.sub("", text)
    text = text.strip(" .,*-_/#:;")
    return text or " ".join(str(raw).upper().split())
