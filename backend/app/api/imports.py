from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlmodel import Session, col, delete, select

from .. import config
from ..db import get_session
from ..importers import pipeline
from ..importers.profiles import ProfileSpec
from ..models import Account, ImportBatch, Transaction

router = APIRouter(prefix="/api/imports", tags=["imports"])


def _problem(exc: Exception) -> HTTPException:
    return HTTPException(status_code=422, detail=str(exc))


@router.post("/files")
async def upload_files(
    files: list[UploadFile], session: Session = Depends(get_session)
) -> list[dict[str, Any]]:
    """Upload one or more CSV files and get sniffing results and a suggested mapping."""
    results: list[dict[str, Any]] = []
    for upload in files:
        raw = await upload.read(config.MAX_UPLOAD_BYTES + 1)
        name = upload.filename or "upload.csv"
        if len(raw) > config.MAX_UPLOAD_BYTES:
            results.append({"filename": name, "error": f"{name} is larger than 20 MB."})
            continue
        try:
            results.append(pipeline.analyze(session, name, raw))
        except pipeline.ImportProblem as exc:
            results.append({"filename": name, "error": str(exc)})
    return results


@router.post("/files/{token}/preview")
def preview(token: str, spec: ProfileSpec) -> dict[str, Any]:
    try:
        return pipeline.preview(token, spec)
    except pipeline.ImportProblem as exc:
        raise _problem(exc) from exc


class NewAccount(BaseModel):
    name: str
    type: str = "checking"
    iban: str = ""
    match_terms: list[str] = []


class StageRequest(BaseModel):
    spec: ProfileSpec
    account_id: int | None = None
    new_account: NewAccount | None = None
    save_profile_name: str | None = None


@router.post("/files/{token}/stage")
def stage(
    token: str, body: StageRequest, session: Session = Depends(get_session)
) -> dict[str, Any]:
    try:
        return pipeline.stage(
            session,
            token,
            body.spec,
            body.account_id,
            body.new_account.model_dump() if body.new_account else None,
            body.save_profile_name,
        )
    except pipeline.ImportProblem as exc:
        raise _problem(exc) from exc


class RuleRequest(BaseModel):
    merchant: str
    category_id: int


class CommitRequest(BaseModel):
    # Row number -> category id (null = uncategorized) for rows the user changed.
    assignments: dict[int, int | None] = Field(default_factory=dict)
    create_rules: list[RuleRequest] = Field(default_factory=list)


@router.post("/files/{token}/commit")
def commit(
    token: str, body: CommitRequest, session: Session = Depends(get_session)
) -> dict[str, Any]:
    try:
        return pipeline.commit(
            session, token, body.assignments, [r.model_dump() for r in body.create_rules]
        )
    except pipeline.ImportProblem as exc:
        raise _problem(exc) from exc


@router.delete("/files/{token}")
def discard(token: str) -> dict[str, bool]:
    pipeline.discard(token)
    return {"ok": True}


@router.get("/batches")
def batches(session: Session = Depends(get_session)) -> list[dict[str, Any]]:
    accounts = {a.id: a.name for a in session.exec(select(Account)).all()}
    rows = session.exec(select(ImportBatch).order_by(col(ImportBatch.imported_at).desc())).all()
    result = []
    for b in rows:
        dates = session.exec(
            select(col(Transaction.booked_on)).where(Transaction.batch_id == b.id)
        ).all()
        result.append(
            {
                **b.model_dump(mode="json"),
                "account_name": accounts.get(b.account_id, "?"),
                "date_from": min(dates).isoformat() if dates else None,
                "date_to": max(dates).isoformat() if dates else None,
            }
        )
    return result


@router.delete("/batches/{batch_id}")
def delete_batch(batch_id: int, session: Session = Depends(get_session)) -> dict[str, int]:
    """Undo an import: removes the batch and every transaction it added."""
    batch = session.get(ImportBatch, batch_id)
    if batch is None:
        raise HTTPException(404, "Import not found")
    result = session.exec(delete(Transaction).where(col(Transaction.batch_id) == batch_id))
    session.delete(batch)
    session.commit()
    return {"deleted_transactions": result.rowcount or 0}
