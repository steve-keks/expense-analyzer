from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app import config
from tests.conftest import FIXTURES, import_file


def test_health_and_database_location(client: TestClient, tmp_path) -> None:  # type: ignore[no-untyped-def]
    body = client.get("/api/health").json()
    assert body["status"] == "ok"
    assert body["database"].startswith(str(tmp_path))
    assert (tmp_path / "data.db").exists()


def test_default_data_dir_is_home(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.delenv("COST_ANALYZER_DATA_DIR", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    assert config.data_dir() == tmp_path / ".cost-analyzer"
    assert config.HOST == "127.0.0.1"


def test_category_crud_merge(client: TestClient) -> None:
    cats = client.get("/api/categories").json()
    shopping = next(c for c in cats if c["name"] == "Shopping" and c["parent_id"] is None)
    created = client.post(
        "/api/categories", json={"name": "Hobby gear", "parent_id": shopping["id"]}
    ).json()
    assert created["color"] == shopping["color"]
    renamed = client.patch(
        f"/api/categories/{created['id']}",
        json={"name": "Outdoor gear", "set_budget": True, "monthly_budget_cents": 5000},
    ).json()
    assert renamed["name"] == "Outdoor gear" and renamed["monthly_budget_cents"] == 5000
    recolor = client.patch(f"/api/categories/{shopping['id']}", json={"color": "#123456"}).json()
    assert recolor["color"] == "#123456"
    assert all(
        c["color"] == "#123456"
        for c in client.get("/api/categories").json()
        if c["parent_id"] == shopping["id"]
    )
    import_file(client, "credit_card.csv", "Card", invert=True)
    clothing = next(c for c in client.get("/api/categories").json() if c["name"] == "Clothing")
    assert clothing["transaction_count"] > 0
    assert client.delete(f"/api/categories/{clothing['id']}").status_code == 422
    merged = client.post(
        "/api/categories/merge", json={"source_id": clothing["id"], "target_id": created["id"]}
    ).json()
    assert merged["moved_transactions"] == clothing["transaction_count"]
    names = {c["name"] for c in client.get("/api/categories").json()}
    assert "Clothing" not in names
    assert (
        client.post("/api/categories", json={"name": "x", "parent_id": created["id"]}).status_code
        == 422
    )


def test_accounts_and_profiles(client: TestClient) -> None:
    acc = client.post(
        "/api/accounts", json={"name": "Savings", "type": "savings", "match_terms": ["SÄÄSTÖTILI"]}
    ).json()
    assert client.post("/api/accounts", json={"name": "Savings"}).status_code == 422
    client.patch(f"/api/accounts/{acc['id']}", json={"name": "Rainy day"})
    assert client.get("/api/accounts").json()[0]["name"] == "Rainy day"
    import_file(client, "intl_generic.csv", "Main", profile_name="Generic")
    profiles = client.get("/api/profiles").json()
    assert profiles[0]["name"] == "Generic"
    main = next(a for a in client.get("/api/accounts").json() if a["name"] == "Main")
    assert client.delete(f"/api/accounts/{main['id']}").status_code == 422
    assert client.delete(f"/api/accounts/{acc['id']}").json() == {"ok": True}
    assert client.delete(f"/api/profiles/{profiles[0]['id']}").json() == {"ok": True}


def test_preferences(client: TestClient) -> None:
    prefs = client.get("/api/preferences").json()
    assert prefs["savings_rate_target"] == 0.2
    assert prefs["protected_categories"] == ["Housing", "Health", "Insurance", "Kids"]
    assert prefs["llm_enabled"] is False
    updated = client.put("/api/preferences", json={"savings_rate_target": 0.3}).json()
    assert updated["savings_rate_target"] == 0.3
    assert client.put("/api/preferences", json={"nope": 1}).status_code == 422


def test_transactions_search_bulk_and_notes(client: TestClient) -> None:
    import_file(client, "fi_op_2026_09.csv", "Checking")
    page = client.post("/api/transactions/search", json={"limit": 10}).json()
    assert page["total"] > 10 and len(page["rows"]) == 10
    assert "fingerprint" not in page["rows"][0]
    wolt = client.post("/api/transactions/search", json={"q": "wolt"}).json()
    assert wolt["total"] == 4
    uncategorized = client.post("/api/transactions/search", json={"uncategorized": True}).json()
    gifts = next(
        c
        for c in client.get("/api/categories").json()
        if c["name"] == "Gifts" and c["parent_id"] is not None
    )
    ids = [r["id"] for r in uncategorized["rows"]]
    assert client.post(
        "/api/transactions/bulk",
        json={"ids": ids, "category_id": gifts["id"], "set_category": True},
    ).json()["affected"] == len(ids)
    assert (
        client.post("/api/transactions/search", json={"uncategorized": True}).json()["total"] == 0
    )
    tx_id = page["rows"][0]["id"]
    client.patch(f"/api/transactions/{tx_id}", json={"note": "birthday"})
    found = client.post("/api/transactions/search", json={"q": "birthday"}).json()
    assert found["rows"][0]["note"] == "birthday"
    month = client.post("/api/transactions/search", json={"month": "2026-09"}).json()
    assert month["total"] == page["total"]
    income = client.post("/api/transactions/search", json={"flow": "income"}).json()
    assert all(r["amount_cents"] > 0 for r in income["rows"])


def test_backup_round_trip(client: TestClient) -> None:
    import_file(client, "fi_op_2026_09.csv", "Checking")
    client.put("/api/preferences", json={"savings_rate_target": 0.25})
    exported = client.get("/api/backup/export")
    assert exported.headers["content-disposition"].startswith("attachment")
    before = client.post("/api/transactions/search", json={}).json()["total"]
    batch = client.get("/api/imports/batches").json()[0]
    client.delete(f"/api/imports/batches/{batch['id']}")
    assert client.post("/api/transactions/search", json={}).json()["total"] == 0
    restored = client.post(
        "/api/backup/import", files={"file": ("backup.json", exported.content, "application/json")}
    )
    assert restored.status_code == 200, restored.text
    assert client.post("/api/transactions/search", json={}).json()["total"] == before
    assert client.get("/api/preferences").json()["savings_rate_target"] == 0.25
    bad = client.post("/api/backup/import", files={"file": ("x.json", b"{}", "application/json")})
    assert bad.status_code == 422


def test_llm_off_by_default_and_ollama_down(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(config, "OLLAMA_URL", "http://127.0.0.1:9")  # nothing listens here
    status = client.get("/api/llm/status").json()
    assert status["available"] is False
    client.put("/api/preferences", json={"llm_enabled": True})
    result = import_file(client, "fi_op_2026_09.csv", "Checking")  # still works
    assert result["commit"]["rows_new"] > 0


def test_llm_refuses_non_local_url(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.categorize import llm

    monkeypatch.setattr(config, "OLLAMA_URL", "http://example.com:11434")
    assert llm.suggest(["X"], ["Other > Miscellaneous"], "m") == {}
    assert llm.status("m")["available"] is False


def test_llm_suggestions_are_low_confidence(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.categorize import llm

    monkeypatch.setattr(
        llm,
        "suggest",
        lambda merchants, paths, model: {m: "Other > Miscellaneous" for m in merchants},
    )
    client.put("/api/preferences", json={"llm_enabled": True})
    raw = (FIXTURES / "fi_op_2026_09.csv").read_bytes()
    upload = client.post(
        "/api/imports/files",
        files=[
            (
                "files",
                (
                    "fi_op_2026_09.csv",
                    raw,
                    "text/csv",
                ),
            )
        ],
    ).json()[0]
    review = client.post(
        f"/api/imports/files/{upload['token']}/stage",
        json={"spec": upload["suggested_spec"], "new_account": {"name": "C"}},
    ).json()
    llm_groups = [g for g in review["groups"] if g["source"] == "llm"]
    assert llm_groups
    assert all(g["confidence"] <= 0.6 and g["needs_review"] for g in llm_groups)
