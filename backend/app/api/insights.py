"""Dashboard, savings, preferences, backup and LLM status."""

from __future__ import annotations

import json
from datetime import date, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel
from sqlmodel import Session, SQLModel, delete, select

from .. import analytics
from .. import preferences as prefs_module
from ..categorize import llm
from ..data import Filters
from ..db import get_session
from ..insights.service import savings_overview, set_finding_state
from ..models import (
    Account,
    BankProfile,
    Category,
    FindingState,
    ImportBatch,
    Preference,
    Rule,
    Transaction,
)

router = APIRouter(prefix="/api", tags=["insights"])


@router.post("/analytics/dashboard")
def dashboard(filters: Filters, session: Session = Depends(get_session)) -> dict[str, Any]:
    return analytics.dashboard(session, filters)


@router.get("/analytics/category-options")
def category_options(session: Session = Depends(get_session)) -> list[dict[str, Any]]:
    return analytics.category_options(session)


@router.get("/savings")
def savings(session: Session = Depends(get_session)) -> dict[str, Any]:
    return savings_overview(session)


class StateRequest(BaseModel):
    action: str  # dismissed | snoozed | done | keep | review | reset


@router.post("/savings/state/{key:path}")
def finding_state(
    key: str, body: StateRequest, session: Session = Depends(get_session)
) -> dict[str, Any]:
    try:
        state = set_finding_state(session, key, body.action)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"key": key, "status": state.status if state else None}


@router.get("/preferences")
def get_preferences(session: Session = Depends(get_session)) -> dict[str, Any]:
    return prefs_module.get_all(session)


@router.put("/preferences")
def put_preferences(
    updates: dict[str, Any], session: Session = Depends(get_session)
) -> dict[str, Any]:
    try:
        return prefs_module.set_many(session, updates)
    except KeyError as exc:
        raise HTTPException(422, f"Unknown preference {exc}") from exc


@router.get("/llm/status")
def llm_status(session: Session = Depends(get_session)) -> dict[str, Any]:
    model = str(prefs_module.get_all(session).get("llm_model", ""))
    return {"model": model, **llm.status(model)}


# --- backup --------------------------------------------------------------------------

BACKUP_TABLES: list[type[SQLModel]] = [
    Account,
    BankProfile,
    Category,
    ImportBatch,
    Rule,
    Transaction,
    Preference,
    FindingState,
]
BACKUP_VERSION = 1


def _encode(value: Any) -> Any:
    if isinstance(value, datetime | date):
        return value.isoformat()
    return value


@router.get("/backup/export")
def export_backup(session: Session = Depends(get_session)) -> Response:
    payload: dict[str, Any] = {
        "app": "cost-analyzer",
        "version": BACKUP_VERSION,
        "exported_at": datetime.now().isoformat(),
        "tables": {},
    }
    for model in BACKUP_TABLES:
        rows = session.exec(select(model)).all()
        payload["tables"][model.__tablename__] = [  # type: ignore[attr-defined]
            {k: _encode(v) for k, v in row.model_dump().items()} for row in rows
        ]
    filename = f"cost-analyzer-backup-{date.today().isoformat()}.json"
    return Response(
        content=json.dumps(payload, ensure_ascii=False, indent=1),
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/backup/import")
async def import_backup(
    file: UploadFile, session: Session = Depends(get_session)
) -> dict[str, int]:
    """Replace all data with the contents of a backup file."""
    try:
        payload = json.loads(await file.read())
        tables = payload["tables"]
        if payload.get("app") != "cost-analyzer":
            raise ValueError("not a Cost Analyzer backup")
    except (ValueError, KeyError, TypeError) as exc:
        raise HTTPException(422, f"This is not a valid backup file ({exc}).") from exc
    counts: dict[str, int] = {}
    for model in reversed(BACKUP_TABLES):
        session.exec(delete(model))  # type: ignore[call-overload]
    session.flush()
    for model in BACKUP_TABLES:
        name = model.__tablename__  # type: ignore[attr-defined]
        rows = tables.get(name, [])
        # Categories reference themselves: insert parents first.
        if model is Category:
            rows = sorted(rows, key=lambda r: r.get("parent_id") is not None)
        for row in rows:
            session.add(model.model_validate(row))
        session.flush()
        counts[str(name)] = len(rows)
    session.commit()
    return counts
