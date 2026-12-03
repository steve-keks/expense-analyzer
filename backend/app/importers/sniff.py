"""Detect encoding, delimiter and the header row of a bank CSV export."""

from __future__ import annotations

import csv
import io
from collections import Counter
from dataclasses import dataclass

from charset_normalizer import from_bytes

DELIMITERS = [";", ",", "\t", "|"]


class SniffError(ValueError):
    pass


def detect_encoding(raw: bytes) -> str:
    if raw.startswith(b"\xef\xbb\xbf"):
        return "utf-8-sig"
    try:
        raw.decode("utf-8")
        return "utf-8"
    except UnicodeDecodeError:
        pass
    # Windows-1252 uses 0x80-0x9F for printable characters (€, ’, „ ...);
    # ISO-8859-1 has control characters there.
    if any(0x80 <= b <= 0x9F for b in raw):
        return "cp1252"
    best = from_bytes(raw, cp_isolation=["cp1252", "latin_1"]).best()
    if best is not None and best.encoding in ("latin_1", "iso8859_1"):
        return "iso-8859-1"
    return "iso-8859-1"


def decode(raw: bytes, encoding: str) -> str:
    text = raw.decode(encoding, errors="replace")
    return text.lstrip("﻿")


def read_records(text: str, delimiter: str) -> list[list[str]]:
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter, quotechar='"')
    return [[cell.strip() for cell in row] for row in reader]


def _looks_like_value(cell: str) -> bool:
    stripped = cell.replace(" ", "").replace(" ", "")
    if not stripped:
        return False
    digits = sum(ch.isdigit() for ch in stripped)
    return digits / len(stripped) > 0.5


@dataclass
class SniffResult:
    encoding: str
    delimiter: str
    skip_rows: int
    headers: list[str]
    records: list[list[str]]  # data records after the header


def _score(records: list[list[str]]) -> tuple[int, int]:
    lengths = [len(r) for r in records if len(r) > 1 and any(r)]
    if not lengths:
        return 0, 0
    width, count = Counter(lengths).most_common(1)[0]
    return count, width


def sniff_text(text: str, encoding: str = "utf-8") -> SniffResult:
    best: tuple[tuple[int, int], str, list[list[str]]] | None = None
    for delimiter in DELIMITERS:
        try:
            records = read_records(text, delimiter)
        except csv.Error:
            continue
        score = _score(records)
        if score[1] < 2:
            continue
        if best is None or score > best[0]:
            best = (score, delimiter, records)
    if best is None:
        raise SniffError(
            "This doesn't look like a CSV file: no consistent columns separated by "
            "';', ',' or tab were found."
        )
    (_, width), delimiter, records = best
    header_index = None
    for index, record in enumerate(records[:40]):
        cells = [c for c in record if c]
        if len(record) >= width - 1 and len(record) >= 2 and len(cells) >= 2:
            textual = sum(not _looks_like_value(c) for c in cells)
            if textual >= max(2, int(len(cells) * 0.6)):
                header_index = index
                break
    if header_index is None:
        raise SniffError("Couldn't find a header row with column names in the first 40 lines.")
    headers = [h.strip() for h in records[header_index]]
    # Name unnamed columns so they can still be mapped.
    headers = [h or f"Column {i + 1}" for i, h in enumerate(headers)]
    return SniffResult(
        encoding=encoding,
        delimiter=delimiter,
        skip_rows=header_index,
        headers=headers,
        records=records[header_index + 1 :],
    )


def sniff(raw: bytes) -> SniffResult:
    if not raw.strip():
        raise SniffError("The file is empty.")
    if b"\x00" in raw[:4096]:
        raise SniffError("This looks like a binary file (for example Excel), not a CSV export.")
    encoding = detect_encoding(raw)
    return sniff_text(decode(raw, encoding), encoding)


def load_with_options(
    raw: bytes, encoding: str, delimiter: str, skip_rows: int
) -> tuple[list[str], list[list[str]]]:
    records = read_records(decode(raw, encoding), delimiter)
    if skip_rows >= len(records):
        raise SniffError("skip_rows is beyond the end of the file")
    headers = [h.strip() or f"Column {i + 1}" for i, h in enumerate(records[skip_rows])]
    return headers, records[skip_rows + 1 :]
