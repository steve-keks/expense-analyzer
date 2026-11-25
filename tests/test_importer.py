import pytest

from expense_analyzer.importer import ImportError_, parse_amount, parse_csv


@pytest.mark.parametrize(
    "text, expected",
    [
        ("-1.234,56", -1234.56),
        ("1,234.56", 1234.56),
        ("12,5 €", 12.5),
        ("-9,99", -9.99),
        ("15,00-", -15.0),
        ("1.000.000", 1000000.0),
        ("42", 42.0),
        ("+12,34", 12.34),
        ("−15,50", -15.5),
    ],
)
def test_parse_amount(text, expected):
    assert parse_amount(text) == expected


def test_german_export_with_preamble_and_cp1252():
    raw = (
        '"Umsatzanzeige";"Girokonto"\n'
        "\n"
        '"Buchungstag";"Beguenstigter/Zahlungspflichtiger";"Verwendungszweck";"Betrag"\n'
        '"03.11.2026";"Bäckerei Huber";"Kartenzahlung";"-4,20"\n'
        '"01.11.2026";"Arbeitgeber GmbH";"Gehalt";"3.250,00"\n'
    ).encode("cp1252")
    df = parse_csv(raw, account="Giro")
    assert list(df["payee"]) == ["Bäckerei Huber", "Arbeitgeber GmbH"]
    assert list(df["amount"]) == [-4.20, 3250.0]
    assert df["date"].iloc[0].strftime("%Y-%m-%d") == "2026-11-03"
    assert (df["account"] == "Giro").all()


def test_english_export_with_iso_dates():
    raw = b"Date,Payee,Description,Amount\n2026-11-02,Netflix,Subscription,-13.99\n"
    df = parse_csv(raw)
    assert df.loc[0, "amount"] == -13.99
    assert df.loc[0, "date"].month == 11


def test_missing_payee_falls_back_to_description():
    raw = "Datum;Buchungstext;Betrag\n05.11.2026;REWE Markt Kartenzahlung;-12,00\n".encode()
    assert parse_csv(raw).loc[0, "payee"] == "REWE Markt Kartenzahlung"


def test_finnish_op_export():
    raw = (
        "Kirjauspäivä;Arvopäivä;Määrä EUROA;Laji;Selitys;Saaja/Maksaja;Saajan tilinumero;"
        "Saajan pankin BIC;Viite;Viesti;Arkistointitunnus;\n"
        "03.11.2026;03.11.2026;-54,20;162;KORTTIOSTO;K-CITYMARKET ESPOO;;;;;123;\n"
        "01.11.2026;01.11.2026;+3100,00;710;PALKKA;TYÖNANTAJA OY;;;;Palkka 11/2026;456;\n"
    ).encode("cp1252")
    df = parse_csv(raw)
    assert list(df["payee"]) == ["K-CITYMARKET ESPOO", "TYÖNANTAJA OY"]
    assert list(df["amount"]) == [-54.20, 3100.0]
    # Empty "Viesti" falls back to "Selitys".
    assert list(df["description"]) == ["KORTTIOSTO", "Palkka 11/2026"]
    assert df.loc[0, "date"].strftime("%Y-%m-%d") == "2026-11-03"


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "cp1252"])
def test_finnish_op_export_quoted(encoding):
    # Exact header row from a real OP export, every field quoted.
    raw = (
        '"Kirjauspäivä";"Arvopäivä";"Määrä EUROA";"Laji";"Selitys";"Saaja/Maksaja";'
        '"Saajan tilinumero";"Saajan pankin BIC";"Viite";"Viesti";"Arkistointitunnus"\n'
        '"24.11.2026";"24.11.2026";"-1.234,56";"106";"TILISIIRTO";"Asunto Oy Koivukuja";'
        '"FI12 3456 7890 1234 56";"OKOYFIHH";"12345";"Vastike 12/2026";"20261124/ABC123"\n'
        '"23.11.2026";"23.11.2026";"-8,90";"162";"KORTTIOSTO";"HESBURGER KAMPPI";'
        '"";"";"";"";"20261123/DEF456"\n'
        '"20.11.2026";"20.11.2026";"+3.100,00";"710";"PALKKA";"Työnantaja Oy";'
        '"";"";"";"Palkka 11/2026";"20261120/GHI789"\n'
    ).encode(encoding)
    df = parse_csv(raw, account="OP")
    assert list(df["date"].dt.strftime("%Y-%m-%d")) == ["2026-11-24", "2026-11-23", "2026-11-20"]
    assert list(df["amount"]) == [-1234.56, -8.90, 3100.0]
    assert list(df["payee"]) == ["Asunto Oy Koivukuja", "HESBURGER KAMPPI", "Työnantaja Oy"]
    assert list(df["description"]) == ["Vastike 12/2026", "KORTTIOSTO", "Palkka 11/2026"]


def test_finnish_nordea_export_with_year_first_dates():
    raw = (
        "Kirjauspäivä;Määrä;Maksaja;Maksunsaaja;Nimi;Otsikko;Viitenumero;Valuutta\n"
        "2026/11/04;-64,70;FI00 1234;;HSL;Kausilippu;;EUR\n"
    ).encode()
    df = parse_csv(raw)
    assert df.loc[0, "payee"] == "HSL"
    assert df.loc[0, "description"] == "Kausilippu"
    assert df.loc[0, "date"].strftime("%Y-%m-%d") == "2026-11-04"


def test_finnish_s_pankki_uses_payer_for_incoming_money():
    raw = (
        "Kirjauspäivä;Maksupäivä;Summa;Tapahtumalaji;Maksaja;Saajan nimi;Saajan tilinumero;"
        "Saajan BIC-tunnus;Viitenumero;Viesti;Arkistointitunnus\n"
        "05.11.2026;05.11.2026;-12,10;KORTTIOSTO;MATTI MEIKÄLÄINEN;S-MARKET KALLIO;;;;;1\n"
        "01.11.2026;01.11.2026;+3100,00;PALKKA;TYÖNANTAJA OY;MATTI MEIKÄLÄINEN;;;;;2\n"
    ).encode()
    df = parse_csv(raw)
    assert list(df["payee"]) == ["S-MARKET KALLIO", "TYÖNANTAJA OY"]


def test_finnish_danske_export_tab_separated():
    raw = "Pvm\tSaaja/Maksaja\tMäärä\tSaldo\n06.11.2026\tRavintola Savoy\t-48,00\t1000,00\n".encode()
    df = parse_csv(raw)
    assert df.loc[0, ["payee", "amount"]].tolist() == ["Ravintola Savoy", -48.0]


def test_unrecognised_file():
    with pytest.raises(ImportError_):
        parse_csv(b"foo;bar\n1;2\n")
