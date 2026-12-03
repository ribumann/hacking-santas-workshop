import os
import socket
import subprocess
import sys
import time
import shutil
from contextlib import contextmanager
from pathlib import Path

import httpx
import pytest
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]


@contextmanager
def running_server(root, database):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    env = dict(os.environ, WORKSHOP_DB=str(database), PYTHONPATH=str(root))
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--host",
                             "127.0.0.1", "--port", str(port)], cwd=root, env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    target = f"http://127.0.0.1:{port}"
    try:
        for _ in range(100):
            if proc.poll() is not None:
                pytest.fail("Workshop server exited during startup")
            try:
                if httpx.get(target, timeout=.2, trust_env=False).status_code == 200:
                    break
            except httpx.HTTPError:
                time.sleep(.1)
        else:
            pytest.fail("Workshop server did not start")
        yield target
    finally:
        proc.terminate()
        proc.wait(timeout=10)


@pytest.fixture
def server(tmp_path):
    with running_server(ROOT, tmp_path / "browser.sqlite3") as target:
        yield target


def test_real_browser_and_replay(server):
    with sync_playwright() as playwright:
        if not Path(playwright.chromium.executable_path).exists():
            pytest.skip("Install Playwright Chromium to run the browser check")
        browser = playwright.chromium.launch(headless=True, executable_path=playwright.chromium.executable_path)
        try:
            page = browser.new_page(viewport={"width": 1280, "height": 900})
            page.goto(server)
            page.locator("#gift-swap summary").first.click()
            assert page.locator("#gift-swap pre").first.is_visible()
            page.locator("#grinch-letter summary").first.click()
            assert page.locator("#grinch-letter pre").first.is_visible()
            page.get_by_role("link", name="Open participant brief (plain text)").click()
            assert "Participant mission brief" in page.locator("body").inner_text()
            page.go_back()
            page.get_by_role("button", name="Choose elf").click()
            page.get_by_role("button", name="Read order").click()
            page.get_by_text('"owner": "ivy"').wait_for()
            page.select_option("#letter", "grinch")
            page.get_by_role("button", name="Process letter").click()
            page.get_by_text('"result": "success"').wait_for()
            page.get_by_label("Gift swap explored").check()
            page.reload()
            assert page.get_by_label("Gift swap explored").is_checked()
            page.set_viewport_size({"width": 390, "height": 844})
            page.locator("#gift-swap summary").first.click()
            page.locator("#grinch-letter summary").first.click()
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
            page.get_by_role("button", name="Read order").click()
            page.get_by_text('"owner": "ivy"').wait_for()
            assert page.evaluate("document.activeElement.id === 'result'")
            replay = subprocess.run([sys.executable, "tools/grinchbot.py", "--target", server,
                                     "--run-id", "browser-baseline"], cwd=ROOT,
                                    capture_output=True, text=True, timeout=25)
            assert replay.returncode == 0, replay.stderr
            assert "web-write: HTTP 200" in replay.stdout
            events = page.request.get(server + "/api/events?run_id=browser-baseline").json()
            assert any(event["surface"] == "assistant" and event["result"] == "success" for event in events)
            assert not any(event["result"] == "rejected" for event in events)
        finally:
            browser.close()


def test_same_replay_before_and_after_repairs(tmp_path):
    shutil.copytree(ROOT / "app", tmp_path / "app", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(ROOT / "tools", tmp_path / "tools", ignore=shutil.ignore_patterns("__pycache__"))
    database = tmp_path / "replay.sqlite3"

    def replay(target, run_id):
        result = subprocess.run([sys.executable, "tools/grinchbot.py", "--target", target,
                                 "--run-id", run_id], cwd=tmp_path, capture_output=True,
                                text=True, timeout=25)
        assert result.returncode == 0, result.stderr
        return result.stdout

    with running_server(tmp_path, database) as target:
        baseline = replay(target, "baseline")
        assert "web-write: HTTP 200" in baseline
        assert '"result":"success"' in baseline
    for mission in ("web", "assistant", "audit"):
        result = subprocess.run([sys.executable, "tools/rescue.py", mission, "--apply"],
                                cwd=tmp_path, capture_output=True, text=True)
        assert result.returncode == 0, result.stderr
    with running_server(tmp_path, database) as target:
        repaired = replay(target, "repaired")
        assert "web-read: HTTP 403" in repaired
        assert "web-write: HTTP 403" in repaired
        assert '"result":"rejected"' in repaired
        with httpx.Client(base_url=target, trust_env=False) as client:
            client.post("/session", data={"actor": "holly"})
            old = client.get("/api/events?run_id=baseline").json()
            new = client.get("/api/events?run_id=repaired").json()
            assert any(e["result"] == "success" and e["target"] == "gift-2" for e in old)
            assert any(e["result"] == "rejected" and e["surface"] == "assistant" for e in new)
            assert client.get("/api/gifts/gift-1").status_code == 200
        verification = subprocess.run([sys.executable, "tools/check_fixes.py", "--target", target],
                                      cwd=tmp_path, capture_output=True, text=True, timeout=25)
        assert verification.returncode == 0, verification.stderr
