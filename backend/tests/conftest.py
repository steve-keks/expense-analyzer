from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session

FIXTURES = Path(__file__).parent / "fixtures"
EXPECTED = json.loads((FIXTURES / "expected.json").read_text(encoding="utf-8"))


@pytest.fixture()
def db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    from app import db as db_module

    monkeypatch.setenv("COST_ANALYZER_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("COST_ANALYZER_DB_URL", raising=False)
    db_module.reset_engine()
    db_module.init_db()
    yield
    db_module.reset_engine()


@pytest.fixture()
def session(db: None) -> Iterator[Session]:
    from app.db import get_engine

    with Session(get_engine()) as s:
        yield s


@pytest.fixture()
def client(db: None) -> Iterator[TestClient]:
    from app.main import app

    # The app only answers requests addressed to this machine (DNS-rebinding guard).
    with TestClient(app, base_url="http://127.0.0.1:8000") as c:
        yield c


def fixture_bytes(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def import_file(
    client: TestClient,
    name: str,
    account: str | int = "Checking",
    *,
    invert: bool | None = None,
    assignments: dict[int, int | None] | None = None,
    create_rules: list[dict[str, object]] | None = None,
    profile_name: str | None = None,
) -> dict:
    """Upload, stage and commit one fixture through the API."""
    upload = client.post(
        "/api/imports/files", files=[("files", (name, fixture_bytes(name), "text/csv"))]
    ).json()[0]
    assert "error" not in upload, upload
    spec = upload["suggested_spec"]
    if invert is not None:
        spec["invert_sign"] = invert
    body: dict = {"spec": spec, "save_profile_name": profile_name}
    if isinstance(account, int):
        body["account_id"] = account
    else:
        existing = [a for a in client.get("/api/accounts").json() if a["name"] == account]
        if existing:
            body["account_id"] = existing[0]["id"]
        else:
            body["new_account"] = {"name": account}
    staged = client.post(f"/api/imports/files/{upload['token']}/stage", json=body)
    assert staged.status_code == 200, staged.text
    review = staged.json()
    committed = client.post(
        f"/api/imports/files/{upload['token']}/commit",
        json={
            "assignments": {str(k): v for k, v in (assignments or {}).items()},
            "create_rules": create_rules or [],
        },
    )
    assert committed.status_code == 200, committed.text
    return {"upload": upload, "review": review, "commit": committed.json()}
