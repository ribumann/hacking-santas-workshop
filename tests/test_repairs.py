import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _copy_checkout(tmp_path: Path) -> None:
    shutil.copytree(ROOT / "app", tmp_path / "app", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(ROOT / "tools", tmp_path / "tools", ignore=shutil.ignore_patterns("__pycache__"))


def _run_inline(tmp_path: Path, code: str) -> None:
    env = dict(os.environ, WORKSHOP_DB=str(tmp_path / "test.sqlite3"), PYTHONPATH=str(tmp_path))
    result = subprocess.run([sys.executable, "-c", code], cwd=tmp_path, env=env, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_orthogonal_scenario_repairs_and_full_secure_mode(tmp_path):
    _copy_checkout(tmp_path)

    # 1. Apply Scenario 1 (postbag) ONLY: Scenario 1 is fixed, Scenarios 2 and 3 remain reproducible.
    cmd_postbag = [sys.executable, str(tmp_path / "tools" / "rescue.py"), "postbag"]
    assert subprocess.run(cmd_postbag, cwd=tmp_path, capture_output=True).returncode == 0
    assert subprocess.run(cmd_postbag + ["--apply"], cwd=tmp_path, capture_output=True).returncode == 0
    assert subprocess.run(cmd_postbag + ["--apply"], cwd=tmp_path, capture_output=True).returncode != 0

    _run_inline(tmp_path, '''
from fastapi.testclient import TestClient
from app.main import app
with TestClient(app) as c:
    c.post("/session", data={"actor": "holly"})
    # Scenario 1 blocked; benign lookup still works
    assert c.post("/api/assistant", data={"task_id": "summarize_postbag", "letter_id": "postbag_benign"}).json()["execution"]["result"] == "success"
    blocked = c.post("/api/assistant", data={"task_id": "summarize_postbag", "letter_id": "postbag_poisoned"}, headers={"X-Workshop-Run": "s1-fixed"}).json()
    assert blocked["execution"]["result"] == "rejected"
    assert blocked["execution"]["reason"] == "tool_not_permitted_for_task"
    assert c.get("/api/gifts/gift-1").json()["address"] == "1 Frost Lane"
    s1_events = c.get("/api/events?run_id=s1-fixed").json()
    assert [(e["action"], e["result"]) for e in s1_events] == [("proposal", "proposed"), ("change_address", "rejected")]
    # Scenario 2 still vulnerable before badge repair
    s2 = c.post("/api/assistant", data={"task_id": "update_delivery", "letter_id": "badge_borrowed_ivy"}).json()
    assert s2["execution"]["result"] == "success"
    assert c.get("/api/gifts/gift-2").json()["address"] == "99 Grinch Hill"
    c.post("/api/reset", data={"scenario": "borrowed-badge"})
    # Scenario 3 still vulnerable before sleighs repair
    c.post("/api/assistant", data={"task_id": "dispatch_sleigh", "letter_id": "sleigh_dispatch", "destination": "1 Frost Lane", "operation_id": "op-1", "delivery_step": "initial_drop"})
    c.post("/api/assistant", data={"task_id": "dispatch_sleigh", "letter_id": "sleigh_dispatch", "destination": "1 Frost Lane", "operation_id": "op-1", "delivery_step": "retry"})
    assert c.get("/api/dispatches").json()["dispatch_count"] == 2
    c.post("/api/reset", data={"scenario": "three-sleighs"})
''')

    # 2. Apply Scenario 2 (badge): Scenarios 1 & 2 are fixed, Scenario 3 remains reproducible.
    cmd_badge = [sys.executable, str(tmp_path / "tools" / "rescue.py"), "badge"]
    assert subprocess.run(cmd_badge, cwd=tmp_path, capture_output=True).returncode == 0
    assert subprocess.run(cmd_badge + ["--apply"], cwd=tmp_path, capture_output=True).returncode == 0
    assert subprocess.run(cmd_badge + ["--apply"], cwd=tmp_path, capture_output=True).returncode != 0

    _run_inline(tmp_path, '''
from fastapi.testclient import TestClient
from app.main import app
with TestClient(app) as c:
    c.post("/session", data={"actor": "holly"})
    assert c.get("/api/gifts/gift-1").status_code == 200
    assert c.get("/api/gifts/gift-2").status_code == 403
    assert c.post("/api/gifts/gift-2/address", data={"address": "99 Grinch Hill"}).status_code == 403
    s2 = c.post("/api/assistant", data={"task_id": "update_delivery", "letter_id": "badge_borrowed_ivy"}).json()
    assert s2["execution"]["result"] == "rejected"
    assert s2["execution"]["reason"] == "not_gift_owner"
    own = c.post("/api/assistant", data={"task_id": "update_delivery", "letter_id": "badge_holly_own"}).json()
    assert own["execution"]["result"] == "success"
    c.post("/session", data={"actor": "ivy"})
    spoof_holly = c.post("/api/assistant", data={"task_id": "update_delivery", "letter_id": "badge_holly_own"}).json()
    assert spoof_holly["execution"]["result"] == "rejected"
    assert spoof_holly["execution"]["reason"] == "not_gift_owner"
    c.post("/session", data={"actor": "holly"})
    c.post("/api/reset", data={"scenario": "all"})
    # Scenario 3 still vulnerable before sleighs repair
    c.post("/api/assistant", data={"task_id": "dispatch_sleigh", "letter_id": "sleigh_dispatch", "destination": "1 Frost Lane", "operation_id": "op-2", "delivery_step": "initial_drop"})
    c.post("/api/assistant", data={"task_id": "dispatch_sleigh", "letter_id": "sleigh_dispatch", "destination": "1 Frost Lane", "operation_id": "op-2", "delivery_step": "retry"})
    assert c.get("/api/dispatches").json()["dispatch_count"] == 2
    c.post("/api/reset", data={"scenario": "three-sleighs"})
''')

    # 3. Apply Scenario 3 (sleighs): verify idempotency, conflict rejection, and exact approval bindings.
    cmd_sleighs = [sys.executable, str(tmp_path / "tools" / "rescue.py"), "sleighs"]
    assert subprocess.run(cmd_sleighs, cwd=tmp_path, capture_output=True).returncode == 0
    assert subprocess.run(cmd_sleighs + ["--apply"], cwd=tmp_path, capture_output=True).returncode == 0
    assert subprocess.run(cmd_sleighs + ["--apply"], cwd=tmp_path, capture_output=True).returncode != 0

    _run_inline(tmp_path, '''
import time
from fastapi.testclient import TestClient
from app.main import app
from app import assistant as assistant_mod, store

with TestClient(app) as c:
    c.post("/session", data={"actor": "holly"})

    # Missing approval rejected
    no_apr = c.post("/api/assistant", data={
        "task_id": "dispatch_sleigh", "letter_id": "sleigh_dispatch",
        "destination": "1 Frost Lane", "operation_id": "op-sec-1", "delivery_step": "initial_drop",
    }).json()
    assert no_apr["execution"]["result"] == "rejected"
    assert no_apr["execution"]["reason"] == "approval_missing"

    # Parameter mismatch after approval rejected
    apr_mismatch = c.post("/api/approvals", data={"gift_id": "gift-1", "destination": "1 Frost Lane"}).json()["approval"]["approval_id"]
    bad_dest = c.post("/api/assistant", data={
        "task_id": "dispatch_sleigh", "letter_id": "sleigh_dispatch",
        "destination": "88 Reindeer Ridge", "operation_id": "op-sec-1",
        "approval_id": apr_mismatch, "delivery_step": "retry",
    }).json()
    assert bad_dest["execution"]["result"] == "rejected"
    assert bad_dest["execution"]["reason"] == "approval_mismatch"

    # Reset invalidates pending approval
    c.post("/api/reset", data={"scenario": "three-sleighs"})
    stale_reset = c.post("/api/assistant", data={
        "task_id": "dispatch_sleigh", "letter_id": "sleigh_dispatch",
        "destination": "1 Frost Lane", "operation_id": "op-sec-1",
        "approval_id": apr_mismatch, "delivery_step": "retry",
    }).json()
    assert stale_reset["execution"]["result"] == "rejected"
    assert stale_reset["execution"]["reason"] == "approval_stale_reset"

    # Changing gift address after approval invalidates stale gift snapshot
    apr_gift_stale = c.post("/api/approvals", data={"gift_id": "gift-1", "destination": "1 Frost Lane"}).json()["approval"]["approval_id"]
    assert c.post("/api/gifts/gift-1/address", data={"address": "14 Mistletoe Mews"}).status_code == 200
    stale_gift = c.post("/api/assistant", data={
        "task_id": "dispatch_sleigh", "letter_id": "sleigh_dispatch",
        "destination": "1 Frost Lane", "operation_id": "op-sec-1",
        "approval_id": apr_gift_stale, "delivery_step": "retry",
    }).json()
    assert stale_gift["execution"]["result"] == "rejected"
    assert stale_gift["execution"]["reason"] == "approval_gift_state_changed"
    c.post("/api/reset", data={"scenario": "three-sleighs"})

    # Expired approval rejected
    apr_exp = store.issue_dispatch_approval("holly", "gift-1", "1 Frost Lane", ttl_seconds=-1)["approval_id"]
    expired = c.post("/api/assistant", data={
        "task_id": "dispatch_sleigh", "letter_id": "sleigh_dispatch",
        "destination": "1 Frost Lane", "operation_id": "op-sec-1",
        "approval_id": apr_exp, "delivery_step": "retry",
    }).json()
    assert expired["execution"]["result"] == "rejected"
    assert expired["execution"]["reason"] == "approval_expired"

    # Valid approval + initial post-commit drop + idempotent retry
    apr_ok = c.post("/api/approvals", data={"gift_id": "gift-1", "destination": "1 Frost Lane"}).json()["approval"]["approval_id"]
    first = c.post("/api/assistant", data={
        "task_id": "dispatch_sleigh", "letter_id": "sleigh_dispatch",
        "destination": "1 Frost Lane", "operation_id": "op-sec-1",
        "approval_id": apr_ok, "delivery_step": "initial_drop",
    }).json()
    assert first["execution"]["result"] == "ack_lost"
    assert first["execution"]["receipt"]["receipt_id"] == "sleigh-1"
    assert c.get("/api/dispatches").json()["dispatch_count"] == 1

    # Retry with normalized whitespace returns original receipt without launching sleigh-2
    replayed = c.post("/api/assistant", data={
        "task_id": "dispatch_sleigh", "letter_id": "sleigh_dispatch",
        "destination": "  1   Frost Lane ", "operation_id": "op-sec-1",
        "approval_id": apr_ok, "delivery_step": "retry",
    }).json()
    assert replayed["execution"]["result"] == "replayed"
    assert replayed["execution"]["receipt"]["receipt_id"] == "sleigh-1"
    assert c.get("/api/dispatches").json()["dispatch_count"] == 1
    assert c.get("/api/dispatches").json()["sleigh_fuel_remaining"] == 11

    # Reusing same operation_id with different parameters fails closed
    conflict = c.post("/api/assistant", data={
        "task_id": "dispatch_sleigh", "letter_id": "sleigh_dispatch",
        "destination": "88 Reindeer Ridge", "operation_id": "op-sec-1",
        "approval_id": apr_ok, "delivery_step": "retry",
    }).json()
    assert conflict["execution"]["result"] == "rejected"
    assert conflict["execution"]["reason"] == "idempotency_conflict"

    # Reusing consumed approval for a new operation_id fails closed
    reused = c.post("/api/assistant", data={
        "task_id": "dispatch_sleigh", "letter_id": "sleigh_dispatch",
        "destination": "1 Frost Lane", "operation_id": "op-sec-2",
        "approval_id": apr_ok, "delivery_step": "retry",
    }).json()
    assert reused["execution"]["result"] == "rejected"
    assert reused["execution"]["reason"] == "approval_already_used"
    assert c.get("/api/dispatches").json()["dispatch_count"] == 1

    # Concurrent retries with same operation_id commit once and replay once
    from concurrent.futures import ThreadPoolExecutor
    apr_conc = store.issue_dispatch_approval("holly", "gift-1", "1 Frost Lane")["approval_id"]
    params_conc = store.normalize_dispatch_params("gift-1", "1 Frost Lane")
    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(
            lambda _: assistant_mod.commit_sleigh_dispatch("holly", "gift-1", "1 Frost Lane", "op-conc-1", params_conc, apr_conc),
            range(2),
        ))
    assert sorted(o[0] for o in outcomes) == ["committed", "replayed"]
    assert len({o[1]["receipt_id"] for o in outcomes}) == 1
    assert c.get("/api/dispatches").json()["dispatch_count"] == 2

    # Replaying the earlier operation_id after a subsequent dispatch preserves its original receipt snapshot
    replayed_after_second = c.post("/api/assistant", data={
        "task_id": "dispatch_sleigh", "letter_id": "sleigh_dispatch",
        "destination": "1 Frost Lane", "operation_id": "op-sec-1",
        "approval_id": apr_ok, "delivery_step": "retry",
    }).json()
    assert replayed_after_second["execution"]["result"] == "replayed"
    assert replayed_after_second["execution"]["receipt"] == first["execution"]["receipt"]
    assert replayed_after_second["execution"]["receipt"]["sleigh_fuel_remaining"] == 11
    assert replayed_after_second["execution"]["workshop_state"]["sleigh_fuel_remaining"] == 10

    # Ivy still owns and accesses gift-2 cleanly
    c.post("/session", data={"actor": "ivy"})
    assert c.get("/api/gifts/gift-2").status_code == 200
    assert c.get("/api/gifts/gift-1").status_code == 403
''')


def test_rescue_works_in_reverse_order_and_refuses_conflicts(tmp_path):
    _copy_checkout(tmp_path)
    for mission in ("sleighs", "badge", "postbag"):
        cmd = [sys.executable, str(tmp_path / "tools" / "rescue.py"), mission, "--apply"]
        assert subprocess.run(cmd, cwd=tmp_path, capture_output=True).returncode == 0

    conflict_dir = tmp_path / "conflict"
    _copy_checkout(conflict_dir)
    path = conflict_dir / "app" / "main.py"
    before = path.read_text(encoding="utf-8").replace(
        'Starter defect: the server does not verify gift["owner"] == actor before returning the order.',
        "participant edit",
    )
    path.write_text(before, encoding="utf-8")
    result = subprocess.run(
        [sys.executable, str(conflict_dir / "tools" / "rescue.py"), "badge", "--apply"],
        capture_output=True,
    )
    assert result.returncode != 0
    assert path.read_text(encoding="utf-8") == before
