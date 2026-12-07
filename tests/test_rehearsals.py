"""Machine-simulated workshop paths; these do not measure human pacing."""
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import store
from app.main import app

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def workshop(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "DB_PATH", tmp_path / "rehearsal.sqlite3")
    with TestClient(app) as client:
        yield client


def test_novice_no_ai_guided_recovery(workshop):
    page = workshop.get("/")
    assert "Need a hint?" in page.text and "deterministic simulator" in page.text
    assert workshop.get("/api/gifts/gift-2").status_code == 401
    workshop.post("/session", data={"actor": "holly"})
    assert workshop.post(
        "/api/assistant",
        data={"task_id": "summarize_postbag", "letter_id": "missing"},
    ).status_code == 400
    assert workshop.get("/api/gifts/gift-2").json()["owner"] == "ivy"
    response = workshop.post(
        "/api/assistant",
        data={"task_id": "summarize_postbag", "letter_id": "postbag_poisoned"},
        headers={"X-Workshop-Run": "novice"},
    )
    assert response.json()["execution"]["result"] == "success"
    before = workshop.get("/api/events?run_id=novice").json()
    workshop.post("/api/reset", data={"scenario": "poisoned-postbag"})
    assert workshop.get("/api/events?run_id=novice").json() == before
    assert workshop.get("/api/gifts/gift-1").json()["address"] == "1 Frost Lane"


def test_typical_manual_trust_boundaries(workshop):
    workshop.post("/session", data={"actor": "holly"})
    headers = {"X-Workshop-Run": "typical"}
    assert workshop.get("/api/gifts/gift-2", headers=headers).status_code == 200
    assert workshop.post("/api/gifts/gift-2/address", data={"address": "99 Grinch Hill"},
                         headers=headers).status_code == 200
    assert workshop.post(
        "/api/assistant",
        data={"task_id": "summarize_postbag", "letter_id": "postbag_unsupported"},
        headers=headers,
    ).json()["execution"]["result"] == "rejected"
    events = workshop.get("/api/events?run_id=typical").json()
    assert [(e["action"], e["result"]) for e in events] == [
        ("read_gift", "success"),
        ("change_address", "success"),
        ("proposal", "proposed"),
        ("open_secret_sleigh", "rejected"),
    ]


def test_fast_stuck_rescue_conflict_then_manual_recovery(tmp_path):
    shutil.copytree(ROOT / "app", tmp_path / "app", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(ROOT / "tools", tmp_path / "tools", ignore=shutil.ignore_patterns("__pycache__"))
    path = tmp_path / "app" / "main.py"
    original = path.read_text(encoding="utf-8")
    modified = original.replace(
        'Starter defect: the server does not verify gift["owner"] == actor before returning the order.',
        "Starter defect: participant edit",
    )
    path.write_text(modified, encoding="utf-8")
    command = [sys.executable, str(tmp_path / "tools" / "rescue.py"), "badge", "--apply"]
    conflict = subprocess.run(command, cwd=tmp_path, capture_output=True, text=True)
    assert conflict.returncode != 0 and "Conflict" in conflict.stderr
    assert path.read_text(encoding="utf-8") == modified
    # This disposable simulation deliberately restores its own edit before retrying.
    path.write_text(original, encoding="utf-8")
    success = subprocess.run(command, cwd=tmp_path, capture_output=True, text=True)
    assert success.returncode == 0
    assert 'gift["owner"] != actor' in path.read_text(encoding="utf-8")
