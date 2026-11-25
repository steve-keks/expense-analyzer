"""Generate samples/girokonto_sample.csv: made-up transactions in a German bank format.

Run with ``uv run python scripts/make_sample.py``.
"""

import random
from datetime import date, timedelta
from pathlib import Path

random.seed(7)

MONTHLY = [
    (1, "Arbeitgeber GmbH", "Gehalt {month}", 3250.00),
    (1, "Hausverwaltung Schmidt", "Miete {month} Whg 3", -980.00),
    (3, "Stadtwerke München", "Abschlag Strom/Gas", -95.00),
    (5, "Telekom Deutschland GmbH", "Rechnung Mobilfunk", -39.95),
    (8, "Netflix International B.V.", "Netflix Monatsabo", -13.99),
    (8, "Spotify AB", "Spotify Premium", -10.99),
    (15, "Allianz Versicherungs-AG", "Haftpflicht Beitrag", -7.50),
    (20, "Urban Sports Club", "Mitgliedschaft", -59.00),
]
RANDOM = [
    ("REWE Markt GmbH", "Kartenzahlung REWE SAGT DANKE", 15, 85, 6),
    ("EDEKA Center", "Kartenzahlung", 10, 60, 3),
    ("ALDI SUED", "Kartenzahlung", 8, 45, 3),
    ("dm-drogerie markt", "Kartenzahlung", 5, 35, 2),
    ("Pizzeria Da Mario", "Kartenzahlung", 18, 55, 2),
    ("Lieferando.de", "Bestellung", 20, 40, 2),
    ("ARAL Tankstelle", "Kartenzahlung Kraftstoff", 45, 80, 2),
    ("AMAZON EU S.A R.L.", "Amazon.de Bestellung", 12, 120, 3),
    ("Apotheke am Markt", "Kartenzahlung", 6, 30, 1),
    ("Bäckerei Huber", "Kartenzahlung", 3, 12, 4),
    ("Geldautomat Sparkasse", "Bargeldauszahlung", 50, 100, 1),
    ("Hans Meier", "Geschenk Geburtstag", 20, 50, 1),
    ("PayPal Europe", "Zahlung an Händler", 10, 70, 2),
]


def german(amount: float) -> str:
    return f"{amount:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


rows = []
for month in (8, 9, 10, 11):
    month_name = date(2026, month, 1).strftime("%m/%Y")
    for day, payee, purpose, amount in MONTHLY:
        rows.append((date(2026, month, day), payee, purpose.format(month=month_name), amount))
    for payee, purpose, low, high, count in RANDOM:
        for _ in range(count):
            day = date(2026, month, 1) + timedelta(days=random.randint(0, 24))
            rows.append((day, payee, purpose, -round(random.uniform(low, high), 2)))
rows.append((date(2026, 10, 12), "AMAZON EU S.A R.L.", "Erstattung Amazon.de", 34.99))
rows.sort(key=lambda row: row[0])

lines = [
    '"Umsatzanzeige";"Girokonto";"DE00 1234 5678 9012 3456 78"',
    '"Zeitraum:";"01.08.2026 - 25.11.2026"',
    "",
    '"Buchungstag";"Valutadatum";"Beguenstigter/Zahlungspflichtiger";"Verwendungszweck";"Betrag";"Waehrung"',
]
for day, payee, purpose, amount in rows:
    d = day.strftime("%d.%m.%Y")
    lines.append(f'"{d}";"{d}";"{payee}";"{purpose}";"{german(amount)}";"EUR"')

out = Path(__file__).resolve().parent.parent / "samples" / "girokonto_sample.csv"
out.parent.mkdir(exist_ok=True)
out.write_text("\n".join(lines) + "\n", encoding="cp1252")
print(f"Wrote {len(rows)} transactions to {out}")
