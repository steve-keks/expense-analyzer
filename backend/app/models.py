"""SQLModel tables (spec section 4). Money is always integer cents in EUR."""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import JSON, Column
from sqlmodel import Field, SQLModel


def utcnow() -> datetime:
    return datetime.now(UTC).replace(microsecond=0)


class Account(SQLModel, table=True):
    __tablename__ = "accounts"
    id: int | None = Field(default=None, primary_key=True)
    name: str = Field(index=True, unique=True)
    iban_masked: str = ""
    currency: str = "EUR"
    type: str = "checking"  # checking | credit | savings
    # Extra names/IBAN fragments that identify this account as a counterparty
    # in other accounts' exports (used for transfer detection).
    match_terms: list[str] = Field(default_factory=list, sa_column=Column(JSON, nullable=False))


class BankProfile(SQLModel, table=True):
    __tablename__ = "bank_profiles"
    id: int | None = Field(default=None, primary_key=True)
    name: str
    header_signature: str = Field(index=True)
    encoding: str = "utf-8"
    delimiter: str = ";"
    skip_rows: int = 0
    column_map: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON, nullable=False))
    date_format: str = "%d.%m.%Y"
    decimal_sep: str = ","
    invert_sign: bool = False


class ImportBatch(SQLModel, table=True):
    __tablename__ = "import_batches"
    id: int | None = Field(default=None, primary_key=True)
    account_id: int = Field(foreign_key="accounts.id", index=True)
    profile_id: int | None = Field(default=None, foreign_key="bank_profiles.id")
    filename: str
    file_sha256: str
    imported_at: datetime = Field(default_factory=utcnow)
    rows_total: int = 0
    rows_new: int = 0
    rows_duplicate: int = 0


class Category(SQLModel, table=True):
    __tablename__ = "categories"
    id: int | None = Field(default=None, primary_key=True)
    name: str
    parent_id: int | None = Field(default=None, foreign_key="categories.id", index=True)
    kind: str = "expense"  # expense | income | transfer
    color: str = "#64748b"
    icon: str = "circle"
    is_essential: bool = False
    monthly_budget_cents: int | None = None


class Transaction(SQLModel, table=True):
    __tablename__ = "transactions"
    id: int | None = Field(default=None, primary_key=True)
    account_id: int = Field(foreign_key="accounts.id", index=True)
    batch_id: int = Field(foreign_key="import_batches.id", index=True)
    fingerprint: str = Field(unique=True, index=True)
    booked_on: date = Field(index=True)
    amount_cents: int
    currency: str = "EUR"
    counterparty_raw: str = ""
    merchant_normalized: str = Field(default="", index=True)
    description: str = ""
    reference: str = ""
    category_id: int | None = Field(default=None, foreign_key="categories.id", index=True)
    category_source: str = "none"  # rule | learned | llm | manual | none
    category_detail: str = ""  # human readable reason, e.g. "rule #14: contains WOLT"
    confidence: float = 0.0
    is_transfer: bool = False
    is_excluded: bool = False
    note: str = ""


class Rule(SQLModel, table=True):
    __tablename__ = "rules"
    id: int | None = Field(default=None, primary_key=True)
    priority: int = Field(default=100, index=True)
    match_field: str = "merchant"  # merchant | counterparty | description | any
    match_type: str = "contains"  # contains | equals | regex | amount_range
    pattern: str = ""
    amount_min: int | None = None  # cents
    amount_max: int | None = None  # cents
    category_id: int = Field(foreign_key="categories.id")
    created_from: str = "user"  # seed | user | correction
    hit_count: int = 0


class Preference(SQLModel, table=True):
    __tablename__ = "preferences"
    key: str = Field(primary_key=True)
    value: Any = Field(default=None, sa_column=Column(JSON))


class FindingState(SQLModel, table=True):
    """User decisions about savings findings and subscriptions (dismiss/snooze/done/keep)."""

    __tablename__ = "finding_states"
    key: str = Field(primary_key=True)
    status: str  # dismissed | snoozed | done | keep | review
    until: date | None = None
    baseline_cents_month: int | None = None
    scope: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON, nullable=False))
    updated_at: datetime = Field(default_factory=utcnow)
