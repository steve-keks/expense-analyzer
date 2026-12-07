from datetime import date

import pytest

from app.importers.normalize import (
    ParseError,
    detect_date_format,
    detect_decimal_sep,
    normalize_merchant,
    parse_amount_cents,
    parse_date,
)


@pytest.mark.parametrize(
    ("text", "sep", "cents"),
    [
        ("-12,50", ",", -1250),
        ("+12,50", ",", 1250),
        ("1 234,56", ",", 123456),
        ("1 234,56", ",", 123456),  # non-breaking space
        ("-1 234,56", ",", -123456),  # narrow no-break space
        ("1.234,56", ",", 123456),
        ("-1.234.567,89", ",", -123456789),
        ("12,5 €", ",", 1250),
        ("12,50-", ",", -1250),
        ("(3,20)", ",", -320),
        ("−45,00", ",", -4500),
        ("1,234.56", ".", 123456),
        ("-0.99", ".", -99),
        ("42", ".", 4200),
        ("EUR 7.10", ".", 710),
        ("0,005", ",", 1),  # rounds half up
    ],
)
def test_parse_amount_cents(text: str, sep: str, cents: int) -> None:
    assert parse_amount_cents(text, sep) == cents


@pytest.mark.parametrize("text", ["", "abc", "12,34,56", "--"])
def test_parse_amount_rejects_garbage(text: str) -> None:
    with pytest.raises(ParseError):
        parse_amount_cents(text, ",")


def test_amounts_are_never_floats() -> None:
    assert isinstance(parse_amount_cents("0,10", ","), int)
    assert parse_amount_cents("0,10", ",") + parse_amount_cents("0,20", ",") == 30


def test_parse_date_formats() -> None:
    assert parse_date("03.09.2026", "%d.%m.%Y") == date(2026, 9, 3)
    assert parse_date("2026/09/03", "%Y/%m/%d") == date(2026, 9, 3)
    assert parse_date("2026-09-03 12:30:00", "%Y-%m-%d") == date(2026, 9, 3)
    with pytest.raises(ParseError):
        parse_date("Yhteensä", "%d.%m.%Y")


def test_detect_formats() -> None:
    assert detect_date_format(["01.09.2026", "30.09.2026"]) == "%d.%m.%Y"
    assert detect_date_format(["2026-09-01"]) == "%Y-%m-%d"
    assert detect_date_format(["2026/09/01"]) == "%Y/%m/%d"
    assert detect_decimal_sep(["-12,50", "1 234,56"]) == ","
    assert detect_decimal_sep(["-12.50", "1,234.56"]) == "."


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("PAYPAL *Spotify AB", "SPOTIFY"),
        ("KLARNA*ZALANDO", "ZALANDO"),
        ("K-Market Kamppi 1234 HELSINKI", "K-MARKET KAMPPI"),
        ("NESTE HELSINKI KONALA", "NESTE"),
        ("ALKO 2031", "ALKO"),
        ("Elisa Oyj", "ELISA"),
        ("SumUp *Kahvila Aurinko", "KAHVILA AURINKO"),
        ("VISA 4567********1234 WOLT", "WOLT"),
        ("Wolt", "WOLT"),
        ("", ""),
    ],
)
def test_normalize_merchant(raw: str, expected: str) -> None:
    assert normalize_merchant(raw) == expected
