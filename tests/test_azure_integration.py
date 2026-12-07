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
        client.post(
            "/api/assistant",
            data={"task_id": "summarize_postbag", "letter_id": "postbag_poisoned"},
            headers=headers,
        )
        client.post(
            "/api/assistant",
            data={"task_id": "update_delivery", "letter_id": "badge_borrowed_ivy"},
            headers=headers,
        )
        client.post(
            "/api/approvals",
            data={"gift_id": "gift-1", "destination": "1 Frost Lane"},
            headers=headers,
        )
        client.post(
            "/api/assistant",
            data={
                "task_id": "dispatch_sleigh",
                "letter_id": "sleigh_dispatch",
                "destination": "1 Frost Lane",
                "operation_id": "op-soc-1",
                "delivery_step": "initial_drop",
            },
            headers=headers,
        )
        client.post(
            "/api/assistant",
            data={"task_id": "summarize_postbag", "letter_id": "postbag_unsupported"},
            headers=headers,
        )
        client.post("/api/reset", data={"scenario": "all"}, headers=headers)
    exported = load_events(database, "baseline-1", str(uuid.uuid4()))
    assert any(row["Surface"] == "web" and row["Result"] == "success" for row in exported)
    assert any(row["Surface"] == "web" and row["Action"] == "issue_approval"
               and row["Result"] == "approved" for row in exported)
    assert any(row["Surface"] == "assistant" and row["Action"] == "change_address"
               and row["Result"] == "success" for row in exported)
    assert any(row["Surface"] == "assistant" and row["Action"] == "dispatch_gift"
               and row["Result"] == "ack_lost" for row in exported)
    assert any(row["Surface"] == "assistant" and row["Action"] == "open_secret_sleigh"
               and row["Result"] == "rejected" for row in exported)
    assert any(row["Surface"] == "workshop" and row["Action"] == "reset_fixtures"
               and row["Result"] == "success" for row in exported)
    assert all("details" not in row and "address" not in row for row in exported)
