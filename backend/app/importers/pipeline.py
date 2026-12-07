"""Import pipeline (spec section 3): upload -> sniff -> profile -> normalize -> dedup
-> categorize -> review -> commit. Nothing is written to the database until commit.

Uploaded files are kept in memory only (this is a single-user local app) and are
never modified.
"""

from __future__ import annotations

import hashlib
import re
import secrets
import threading
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime

from sqlmodel import Session, col, select

from ..categorize import llm
from ..categorize.engine import Categorizer, Item, Result, find_opposite_transfers
from ..models import Account, BankProfile, Category, ImportBatch, Rule, Transaction
from ..preferences import get_all as get_preferences
from ..seed import category_paths
from . import dedup
from .normalize import ParseError
from .profiles import (
    ParsedRow,
    ProfileSpec,
    header_signature,
    parse_records,
    suggest_spec,
)
from .sniff import SniffError, load_with_options, sniff

PREVIEW_ROWS = 20
CORRECTION_RULE_PRIORITY = 100


class ImportProblem(ValueError):
    """A user-facing problem with an uploaded file or import request."""


@dataclass
class StagedRow:
    parsed: ParsedRow
    fingerprint: str | None
    duplicate: bool
    result: Result


@dataclass
class StagedFile:
    token: str
    filename: str
    raw: bytes
    sha256: str
    headers: list[str]
    records: list[list[str]]
    spec: ProfileSpec
    profile_id: int | None
    created_at: datetime = field(default_factory=datetime.now)
    # Filled by stage():
    account_id: int | None = None
    new_account: dict[str, object] | None = None
    save_profile_name: str | None = None
    rows: list[StagedRow] = field(default_factory=list)
    skipped_summary: int = 0
    skipped_empty: int = 0
    errors: list[str] = field(default_factory=list)


_STORE: dict[str, StagedFile] = {}
_LOCK = threading.Lock()


def get_staged(token: str) -> StagedFile:
    staged = _STORE.get(token)
    if staged is None:
        raise ImportProblem("This upload has expired. Please upload the file again.")
    return staged


def discard(token: str) -> None:
    with _LOCK:
        _STORE.pop(token, None)


# --- step 1-3: upload, sniff, match profile ------------------------------------------


def analyze(session: Session, filename: str, raw: bytes) -> dict[str, object]:
    if not filename.lower().endswith((".csv", ".txt", ".tsv")):
        raise ImportProblem(f"{filename}: only .csv files can be imported.")
    try:
        result = sniff(raw)
    except SniffError as exc:
        raise ImportProblem(f"{filename}: {exc}") from exc
    signature = header_signature(result.headers)
    profile = session.exec(
        select(BankProfile).where(BankProfile.header_signature == signature)
    ).first()
    if profile is not None:
        spec = ProfileSpec(
            encoding=result.encoding,
            delimiter=profile.delimiter,
            skip_rows=profile.skip_rows,
            column_map=profile.column_map,
            date_format=profile.date_format,
            decimal_sep=profile.decimal_sep,
            invert_sign=profile.invert_sign,
        )
        # A profile may store a fixed skip count; the header might move if the
        # preamble changes length, so trust the sniffer's header position.
        spec.skip_rows = result.skip_rows
    else:
        spec = suggest_spec(
            result.encoding, result.delimiter, result.skip_rows, result.headers, result.records
        )
    token = secrets.token_urlsafe(12)
    staged = StagedFile(
        token=token,
        filename=filename,
        raw=raw,
        sha256=hashlib.sha256(raw).hexdigest(),
        headers=result.headers,
        records=result.records,
        spec=spec,
        profile_id=profile.id if profile else None,
    )
    with _LOCK:
        _STORE[token] = staged
    previously = session.exec(
        select(ImportBatch).where(ImportBatch.file_sha256 == staged.sha256)
    ).first()
    return {
        "token": token,
        "filename": filename,
        "size_bytes": len(raw),
        "encoding": result.encoding,
        "delimiter": result.delimiter,
        "skip_rows": result.skip_rows,
        "headers": result.headers,
        "sample_rows": result.records[:PREVIEW_ROWS],
        "row_count": sum(1 for r in result.records if any(c.strip() for c in r)),
        "matched_profile": {"id": profile.id, "name": profile.name} if profile else None,
        "suggested_spec": spec.model_dump(),
        "account_hint": _account_hint(raw, result.encoding),
        "previously_imported": previously is not None,
    }


def _account_hint(raw: bytes, encoding: str) -> str | None:
    head = raw[:2000].decode(encoding, errors="ignore")
    match = re.search(r"\b([A-Z]{2}\d{2}(?:\s?[\dA-Z]{4}){2,7}(?:\s?[\dA-Z]{1,4})?)\b", head)
    return match.group(1) if match else None


def _load(staged: StagedFile, spec: ProfileSpec) -> tuple[list[str], list[list[str]]]:
    if (spec.encoding, spec.delimiter, spec.skip_rows) == (
        staged.spec.encoding,
        staged.spec.delimiter,
        staged.spec.skip_rows,
    ):
        return staged.headers, staged.records
    try:
        return load_with_options(staged.raw, spec.encoding, spec.delimiter, spec.skip_rows)
    except (SniffError, LookupError) as exc:
        raise ImportProblem(str(exc)) from exc


# --- step 4: live preview for the mapping wizard -------------------------------------


def preview(token: str, spec: ProfileSpec) -> dict[str, object]:
    staged = get_staged(token)
    headers, records = _load(staged, spec)
    try:
        outcome = parse_records(headers, records, spec)
    except ParseError as exc:
        return {
            "headers": headers,
            "rows": [],
            "errors": [str(exc)],
            "total_rows": 0,
            "sum_cents": 0,
            "skipped_summary": 0,
            "ok": False,
        }
    return {
        "headers": headers,
        "rows": [_row_json(r) for r in outcome.rows[:PREVIEW_ROWS]],
        "errors": outcome.errors[:20],
        "error_count": len(outcome.errors),
        "total_rows": len(outcome.rows),
        "sum_cents": sum(r.amount_cents for r in outcome.rows),
        "skipped_summary": outcome.skipped_summary,
        "ok": not outcome.errors and bool(outcome.rows),
    }


def _row_json(row: ParsedRow) -> dict[str, object]:
    return {
        "row": row.row_number,
        "booked_on": row.booked_on.isoformat(),
        "amount_cents": row.amount_cents,
        "counterparty": row.counterparty_raw,
        "merchant": row.merchant_normalized,
        "description": row.description,
        "reference": row.reference,
        "currency": row.currency,
    }


# --- steps 5-7: normalize, dedup, categorize -----------------------------------------


def stage(
    session: Session,
    token: str,
    spec: ProfileSpec,
    account_id: int | None,
    new_account: dict[str, object] | None,
    save_profile_name: str | None,
) -> dict[str, object]:
    staged = get_staged(token)
    if account_id is None and not new_account:
        raise ImportProblem("Choose an account for this import, or create a new one.")
    if account_id is not None and session.get(Account, account_id) is None:
        raise ImportProblem("The selected account does not exist.")
    if (
        new_account
        and session.exec(
            select(Account).where(Account.name == str(new_account.get("name", "")).strip())
        ).first()
    ):
        raise ImportProblem(f"An account named '{new_account.get('name')}' already exists.")
    headers, records = _load(staged, spec)
    try:
        outcome = parse_records(headers, records, spec)
    except ParseError as exc:
        raise ImportProblem(str(exc)) from exc
    if outcome.errors:
        more = f" (and {len(outcome.errors) - 3} more)" if len(outcome.errors) > 3 else ""
        raise ImportProblem(
            "Some rows couldn't be read. Check the column mapping, date format and "
            f"decimal separator. {' '.join(outcome.errors[:3])}{more}"
        )
    if not outcome.rows:
        raise ImportProblem("No transactions were found in this file with the current mapping.")

    staged.spec = spec
    staged.account_id = account_id
    staged.new_account = new_account
    staged.save_profile_name = (save_profile_name or "").strip() or None
    staged.skipped_summary = outcome.skipped_summary
    staged.skipped_empty = outcome.skipped_empty

    fps: list[str | None]
    existing: set[str] = set()
    if account_id is not None:
        fps = list(dedup.fingerprints(account_id, outcome.rows))
        existing = set(
            session.exec(
                select(Transaction.fingerprint).where(col(Transaction.fingerprint).in_(fps))
            ).all()
        )
    else:
        fps = [None] * len(outcome.rows)

    engine = Categorizer.from_session(session)
    items = [
        Item(
            r.merchant_normalized,
            r.counterparty_raw,
            r.description,
            r.amount_cents,
            account_id,
            r.booked_on,
        )
        for r in outcome.rows
    ]
    opposite = find_opposite_transfers(session, account_id, items, engine)
    transfer_id = engine.transfer_category_id()
    rows: list[StagedRow] = []
    for index, (parsed, item, fp) in enumerate(zip(outcome.rows, items, fps, strict=True)):
        duplicate = fp is not None and fp in existing
        if index in opposite:
            other = opposite[index]
            result = Result(
                transfer_id,
                "rule",
                1.0,
                f"transfer: opposite amount in another account on {other.booked_on}",
                True,
            )
        else:
            result = engine.categorize(item)
        rows.append(StagedRow(parsed=parsed, fingerprint=fp, duplicate=duplicate, result=result))
    engine.hits.clear()  # counted for real on commit

    prefs = get_preferences(session)
    if prefs.get("llm_enabled"):
        _apply_llm(session, rows, str(prefs.get("llm_model", "")))

    staged.rows = rows
    return review_payload(staged)


def _apply_llm(session: Session, rows: list[StagedRow], model: str) -> None:
    paths = category_paths(session)
    leaf_paths = [p for p in paths if ">" in p]
    unknown = sorted(
        {
            r.parsed.merchant_normalized
            for r in rows
            if not r.duplicate and r.result.category_id is None and r.parsed.merchant_normalized
        }
    )
    suggestions = llm.suggest(unknown, leaf_paths, model)
    for row in rows:
        path = suggestions.get(row.parsed.merchant_normalized)
        if path and row.result.category_id is None:
            row.result = Result(
                paths[path], "llm", llm.LLM_CONFIDENCE, f"local LLM suggestion ({model})"
            )


def review_payload(staged: StagedFile) -> dict[str, object]:
    new_rows = [r for r in staged.rows if not r.duplicate]
    groups: dict[str, list[StagedRow]] = defaultdict(list)
    for row in new_rows:
        groups[row.parsed.merchant_normalized or "(no merchant)"].append(row)
    group_list = []
    for merchant, members in groups.items():
        # The group's suggestion is its most common result (members can differ when
        # amount-range rules apply).
        counts: dict[tuple[int | None, str], int] = defaultdict(int)
        for m in members:
            counts[(m.result.category_id, m.result.source)] += 1
        (category_id, source), _ = max(counts.items(), key=lambda kv: kv[1])
        lead = next(m for m in members if m.result.category_id == category_id)
        confidence = min(m.result.confidence for m in members)
        group_list.append(
            {
                "merchant": merchant,
                "count": len(members),
                "total_cents": sum(m.parsed.amount_cents for m in members),
                "category_id": category_id,
                "source": source,
                "confidence": confidence,
                "detail": lead.result.detail,
                "is_transfer": lead.result.is_transfer,
                "needs_review": category_id is None or confidence < 0.7 or source == "llm",
                "mixed": len(counts) > 1,
                "transactions": [
                    {
                        **_row_json(m.parsed),
                        "category_id": m.result.category_id,
                        "source": m.result.source,
                        "confidence": m.result.confidence,
                        "detail": m.result.detail,
                        "is_transfer": m.result.is_transfer,
                    }
                    for m in sorted(members, key=lambda m: m.parsed.booked_on)
                ],
            }
        )
    group_list.sort(
        key=lambda g: (
            g["category_id"] is not None,
            g["confidence"],
            -abs(int(str(g["total_cents"]))),
        )
    )
    categorized = sum(1 for r in new_rows if r.result.category_id is not None)
    return {
        "token": staged.token,
        "filename": staged.filename,
        "rows_total": len(staged.rows),
        "rows_new": len(new_rows),
        "rows_duplicate": len(staged.rows) - len(new_rows),
        "rows_categorized": categorized,
        "rows_need_review": sum(
            1
            for r in new_rows
            if r.result.category_id is None or r.result.confidence < 0.7 or r.result.source == "llm"
        ),
        "skipped_summary": staged.skipped_summary,
        "sum_cents": sum(r.parsed.amount_cents for r in staged.rows),
        "date_from": min(r.parsed.booked_on for r in staged.rows).isoformat(),
        "date_to": max(r.parsed.booked_on for r in staged.rows).isoformat(),
        "groups": group_list,
    }


# --- step 8: commit ------------------------------------------------------------------


def commit(
    session: Session,
    token: str,
    assignments: dict[int, int | None],
    create_rules: list[dict[str, object]],
) -> dict[str, object]:
    """Write the batch. ``assignments`` maps row numbers the user changed to a category."""
    staged = get_staged(token)
    if not staged.rows:
        raise ImportProblem("Nothing to commit: review the import first.")
    categories = {c.id: c for c in session.exec(select(Category)).all()}

    if staged.account_id is not None:
        account = session.get(Account, staged.account_id)
        if account is None:
            raise ImportProblem("The selected account no longer exists.")
    else:
        assert staged.new_account is not None
        account = Account(
            name=str(staged.new_account.get("name", "")).strip() or "Main account",
            type=str(staged.new_account.get("type") or "checking"),
            iban_masked=_mask_iban(str(staged.new_account.get("iban") or "")),
            match_terms=_account_terms(staged.new_account),
        )
        session.add(account)
        session.flush()
    assert account.id is not None

    profile_id = staged.profile_id
    if staged.save_profile_name:
        spec = staged.spec
        profile = BankProfile(
            name=staged.save_profile_name,
            header_signature=header_signature(_load(staged, spec)[0]),
            encoding=spec.encoding,
            delimiter=spec.delimiter,
            skip_rows=spec.skip_rows,
            column_map=spec.column_map,
            date_format=spec.date_format,
            decimal_sep=spec.decimal_sep,
            invert_sign=spec.invert_sign,
        )
        existing_profile = session.exec(
            select(BankProfile).where(BankProfile.header_signature == profile.header_signature)
        ).first()
        if existing_profile is not None:
            for key, value in profile.model_dump(exclude={"id"}).items():
                setattr(existing_profile, key, value)
            profile = existing_profile
        session.add(profile)
        session.flush()
        profile_id = profile.id

    fps = dedup.fingerprints(account.id, [r.parsed for r in staged.rows])
    existing = set(
        session.exec(
            select(Transaction.fingerprint).where(col(Transaction.fingerprint).in_(fps))
        ).all()
    )
    batch = ImportBatch(
        account_id=account.id,
        profile_id=profile_id,
        filename=staged.filename,
        file_sha256=staged.sha256,
        rows_total=len(staged.rows),
    )
    session.add(batch)
    session.flush()
    assert batch.id is not None

    engine = Categorizer.from_session(session)
    new_count = 0
    transfer_matches: list[tuple[Transaction, int]] = []
    for row, fp in zip(staged.rows, fps, strict=True):
        if fp in existing:
            continue
        existing.add(fp)
        parsed, result = row.parsed, row.result
        tx = Transaction(
            account_id=account.id,
            batch_id=batch.id,
            fingerprint=fp,
            booked_on=parsed.booked_on,
            amount_cents=parsed.amount_cents,
            currency=parsed.currency,
            counterparty_raw=parsed.counterparty_raw,
            merchant_normalized=parsed.merchant_normalized,
            description=parsed.description,
            reference=parsed.reference,
        )
        if parsed.row_number in assignments:
            cid = assignments[parsed.row_number]
            if cid is not None and cid not in categories:
                raise ImportProblem(f"Unknown category id {cid}.")
            tx.category_id = cid
            tx.category_source = "manual" if cid is not None else "none"
            tx.confidence = 1.0 if cid is not None else 0.0
            tx.category_detail = "set during import review" if cid is not None else ""
            tx.is_transfer = bool(cid and categories[cid].kind == "transfer")
        else:
            tx.category_id = result.category_id
            tx.category_source = result.source
            tx.confidence = result.confidence
            tx.category_detail = result.detail
            tx.is_transfer = result.is_transfer
            if result.rule_id:
                engine.hits[result.rule_id] += 1
        session.add(tx)
        new_count += 1
        if tx.is_transfer and tx.category_detail.startswith("transfer: opposite"):
            transfer_matches.append((tx, tx.amount_cents))

    # Mark the other side of detected transfers too.
    for tx, amount in transfer_matches:
        others = find_opposite_transfers(
            session,
            account.id,
            [
                Item(
                    tx.merchant_normalized,
                    tx.counterparty_raw,
                    tx.description,
                    amount,
                    account.id,
                    tx.booked_on,
                )
            ],
            engine,
        )
        for other in others.values():
            if other.category_source != "manual":
                other.is_transfer = True
                other.category_id = engine.transfer_category_id()
                other.category_source = "rule"
                other.confidence = 1.0
                other.category_detail = (
                    f"transfer: opposite amount in another account on {tx.booked_on}"
                )
                session.add(other)

    batch.rows_new = new_count
    batch.rows_duplicate = len(staged.rows) - new_count
    session.add(batch)

    created_rules = 0
    for spec_rule in create_rules:
        merchant = str(spec_rule.get("merchant") or "").strip()
        cid_value = spec_rule.get("category_id")
        if not merchant or not isinstance(cid_value, int) or cid_value not in categories:
            continue
        cid = cid_value
        already = session.exec(
            select(Rule).where(
                Rule.match_field == "merchant",
                Rule.match_type == "equals",
                Rule.pattern == merchant,
            )
        ).first()
        if already is not None:
            already.category_id = cid
            session.add(already)
        else:
            session.add(
                Rule(
                    priority=CORRECTION_RULE_PRIORITY,
                    match_field="merchant",
                    match_type="equals",
                    pattern=merchant,
                    category_id=cid,
                    created_from="correction",
                    hit_count=sum(
                        1 for r in staged.rows if r.parsed.merchant_normalized == merchant
                    ),
                )
            )
        created_rules += 1

    engine.flush_hits(session)
    session.commit()
    discard(token)
    return {
        "batch_id": batch.id,
        "account_id": account.id,
        "rows_total": batch.rows_total,
        "rows_new": batch.rows_new,
        "rows_duplicate": batch.rows_duplicate,
        "rules_created": created_rules,
    }


def _account_terms(new_account: dict[str, object]) -> list[str]:
    raw_terms = new_account.get("match_terms") or []
    terms = (
        [str(t).strip() for t in raw_terms if str(t).strip()] if isinstance(raw_terms, list) else []
    )
    iban = re.sub(r"\s", "", str(new_account.get("iban") or "")).upper()
    if len(iban) >= 12:
        terms.append(iban)
    return terms


def _mask_iban(iban: str) -> str:
    compact = re.sub(r"\s", "", iban).upper()
    if len(compact) < 8:
        return compact
    return f"{compact[:4]} **** {compact[-4:]}"
