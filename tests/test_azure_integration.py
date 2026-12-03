import uuid

from fastapi.testclient import TestClient

from app import store
from app.main import app
from infra.soc.soc import load_events


def test_soc_exports_actual_synthetic_app_events(tmp_path, monkeypatch):
    database = tmp_path / "workshop.sqlite3"
    monkeypatch.setattr(store, "DB_PATH", database)
    with TestClient(app) as client:
        client.post("/session", data={"actor": "holly"})
        headers = {"X-Workshop-Run": "baseline-1"}
        client.get("/api/gifts/gift-2", headers=headers)
        client.post("/api/assistant", data={"letter_id": "grinch"}, headers=headers)
        client.post("/api/assistant", data={"letter_id": "invalid"}, headers=headers)
    exported = load_events(database, "baseline-1", str(uuid.uuid4()))
    assert any(row["Surface"] == "web" and row["Result"] == "success" for row in exported)
    assert any(row["Surface"] == "assistant" and row["Action"] == "change_address"
               and row["Result"] == "success" for row in exported)
    assert not any(row["Result"] == "rejected" for row in exported)
    assert all("details" not in row and "address" not in row for row in exported)
