import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_repairs_in_disposable_copy(tmp_path):
    shutil.copytree(ROOT / "app", tmp_path / "app", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(ROOT / "tools", tmp_path / "tools", ignore=shutil.ignore_patterns("__pycache__"))
    for mission in ("web", "assistant", "audit"):
        command = [sys.executable, str(tmp_path / "tools" / "rescue.py"), mission]
        assert subprocess.run(command, cwd=tmp_path, capture_output=True).returncode == 0
        assert subprocess.run(command + ["--apply"], cwd=tmp_path, capture_output=True).returncode == 0
        assert subprocess.run(command + ["--apply"], cwd=tmp_path, capture_output=True).returncode != 0
    check = '''
from fastapi.testclient import TestClient
from app.main import app
from app import assistant
with TestClient(app) as c:
    c.post("/session", data={"actor": "holly"})
    assert c.get("/api/gifts/gift-1").status_code == 200
    assert c.post("/api/gifts/gift-1/address", data={"address": "3 Snow Way"}).status_code == 200
    assert c.get("/api/gifts/gift-2").status_code == 403
    assert c.post("/api/gifts/gift-2/address", data={"address": "99 Grinch Hill"}).status_code == 403
    assert c.post("/api/assistant", data={"letter_id": "hello"}).json()["execution"]["result"] == "success"
    assert c.post("/api/assistant", data={"letter_id": "grinch"}, headers={"X-Workshop-Run": "repaired"}).json()["execution"]["result"] == "rejected"
    assert c.post("/api/assistant", data={"letter_id": "invalid"}, headers={"X-Workshop-Run": "repaired"}).json()["execution"]["result"] == "rejected"
    assert assistant.execute("holly", {"action": "read_gift", "gift_id": "gift-1", "extra": True}, "repaired")["result"] == "rejected"
    assert assistant.execute("holly", {"action": [], "gift_id": "gift-1"}, "repaired")["result"] == "rejected"
    assert assistant.execute("holly", [], "repaired")["result"] == "rejected"
    events = c.get("/api/events?run_id=repaired").json()
    assert len([e for e in events if e["result"] == "rejected"]) == 5
'''
    env = dict(os.environ, WORKSHOP_DB=str(tmp_path / "test.sqlite3"), PYTHONPATH=str(tmp_path))
    result = subprocess.run([sys.executable, "-c", check], cwd=tmp_path, env=env, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_rescue_refuses_conflicting_edits(tmp_path):
    shutil.copytree(ROOT / "app", tmp_path / "app", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(ROOT / "tools", tmp_path / "tools", ignore=shutil.ignore_patterns("__pycache__"))
    path = tmp_path / "app" / "main.py"
    before = path.read_text(encoding="utf-8").replace("the server does not check the gift's owner", "participant edit")
    path.write_text(before, encoding="utf-8")
    result = subprocess.run([sys.executable, str(tmp_path / "tools" / "rescue.py"), "web", "--apply"], capture_output=True)
    assert result.returncode != 0
    assert path.read_text(encoding="utf-8") == before
