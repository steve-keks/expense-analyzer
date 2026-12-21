from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import db as db_module
from app.security import allowed_origins, is_request_allowed

from .conftest import import_file

ORIGINS = allowed_origins(8000)
WIPE = b'{"app": "cost-analyzer", "tables": {}}'


@pytest.mark.parametrize(
    ("method", "origin", "fetch_site", "allowed"),
    [
        # The app's own pages
        ("POST", "http://127.0.0.1:8000", "same-origin", True),
        ("POST", "http://localhost:8000", None, True),
        ("DELETE", "http://[::1]:8000", None, True),
        ("PATCH", "http://127.0.0.1:5173", "same-site", True),  # Vite dev server
        ("POST", None, "same-origin", True),
        ("POST", None, "none", True),
        # Not from a browser page (curl, scripts): cannot be forged cross-site
        ("POST", None, None, True),
        # Reads are never blocked
        ("GET", "https://evil.example", "cross-site", True),
        # Cross-site writes
        ("POST", "https://evil.example", "cross-site", False),
        ("PUT", "https://evil.example", None, False),
        ("DELETE", "null", "cross-site", False),
        ("POST", None, "cross-site", False),
        ("POST", None, "same-site", False),
        ("POST", "http://127.0.0.1:9999", "same-site", False),  # other local port
        ("POST", "http://127.0.0.1.evil.example:8000", "cross-site", False),
    ],
)
def test_is_request_allowed(
    method: str, origin: str | None, fetch_site: str | None, allowed: bool
) -> None:
    assert is_request_allowed(method, origin, fetch_site, ORIGINS) is allowed


def _count(client: TestClient) -> int:
    return client.post("/api/transactions/search", json={}).json()["total"]


def test_cross_site_backup_import_is_blocked(client: TestClient) -> None:
    import_file(client, "fi_op_2026_09.csv", "Checking")
    before = _count(client)
    assert before > 0
    response = client.post(
        "/api/backup/import",
        files={"file": ("b.json", WIPE, "application/json")},
        headers={"Origin": "https://evil.example", "Sec-Fetch-Site": "cross-site"},
    )
    assert response.status_code == 403
    assert _count(client) == before


def test_cross_site_upload_and_delete_are_blocked(client: TestClient) -> None:
    import_file(client, "fi_op_2026_09.csv", "Checking")
    evil = {"Sec-Fetch-Site": "cross-site"}
    upload = client.post(
        "/api/imports/files", files=[("files", ("x.csv", b"a;b\n1;2\n", "text/csv"))], headers=evil
    )
    assert upload.status_code == 403
    batch = client.get("/api/imports/batches").json()[0]
    assert client.delete(f"/api/imports/batches/{batch['id']}", headers=evil).status_code == 403
    assert len(client.get("/api/imports/batches").json()) == 1


def test_same_origin_requests_still_work(client: TestClient) -> None:
    import_file(client, "fi_op_2026_09.csv", "Checking")
    own = {"Origin": "http://127.0.0.1:8000", "Sec-Fetch-Site": "same-origin"}
    response = client.post(
        "/api/backup/import", files={"file": ("b.json", WIPE, "application/json")}, headers=own
    )
    assert response.status_code == 200, response.text
    assert _count(client) == 0


def test_cross_site_reads_are_not_blocked(client: TestClient) -> None:
    response = client.get("/api/health", headers={"Origin": "https://evil.example"})
    assert response.status_code == 200


@pytest.mark.parametrize("host", ["127.0.0.1:8000", "localhost:8000", "[::1]:8000", "localhost"])
def test_local_host_headers_are_served(client: TestClient, host: str) -> None:
    assert client.get("/api/health", headers={"Host": host}).status_code == 200


@pytest.mark.parametrize(
    "host", ["rebind.evil.example:8000", "127.0.0.1.evil.example", "evil.example", "0.0.0.0:8000"]
)
def test_dns_rebinding_hosts_are_rejected(client: TestClient, host: str) -> None:
    """A page whose domain re-resolves to 127.0.0.1 must not read or change data."""
    import_file(client, "fi_op_2026_09.csv", "Checking")
    before = _count(client)
    rebind = {"Host": host, "Sec-Fetch-Site": "same-origin"}  # same-origin after rebinding
    assert client.get("/api/backup/export", headers=rebind).status_code == 400
    wipe = client.post(
        "/api/backup/import", files={"file": ("b.json", WIPE, "application/json")}, headers=rebind
    )
    assert wipe.status_code == 400
    assert _count(client) == before


def test_database_is_private_to_the_user(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    folder = tmp_path / "data"
    monkeypatch.setenv("COST_ANALYZER_DATA_DIR", str(folder))
    monkeypatch.delenv("COST_ANALYZER_DB_URL", raising=False)
    file = folder / "data.db"
    try:
        db_module.reset_engine()
        db_module.init_db()
        assert folder.stat().st_mode & 0o777 == 0o700
        assert file.stat().st_mode & 0o777 == 0o600

        # An older, world-readable database is tightened on the next start.
        db_module.reset_engine()
        file.chmod(0o644)
        db_module.init_db()
        with db_module.get_engine().connect():
            assert {f.stat().st_mode & 0o777 for f in folder.iterdir()} == {0o600}
    finally:
        db_module.reset_engine()
