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
            home_resp = page.goto(server)
            assert home_resp.headers.get("cache-control") == "no-cache"
            html_content = page.content()
            assert "/static/style.css?v=" in html_content
            assert "/static/workshop.js?v=" in html_content
            for asset_url in (f"{server}/static/style.css", f"{server}/static/workshop.js"):
                asset_resp = page.request.get(asset_url)
                assert asset_resp.status == 200
                assert asset_resp.headers.get("cache-control") == "no-cache"

            assert page.get_by_role("button", name="Start as Holly").is_visible()
            assert not page.context.cookies()
            assert page.locator("#dispatch-desk").get_attribute("tabindex") == "-1"
            page.keyboard.press("Tab")
            assert page.locator(".skip-link").is_visible()
            page.keyboard.press("Enter")
            assert page.evaluate("document.activeElement?.id") == "dispatch-desk"

            # Unsigned-in JSON convenience link stays in workspace and shows clear status banner
            page.get_by_role("link", name="View structured events (JSON)").click()
            page.get_by_role("status").filter(has_text="Sign in as an elf before sending requests").wait_for()
            assert page.url.split("#")[0].rstrip("/") == server.rstrip("/")
            assert "HTTP 401" in page.locator("#result").inner_text()
            page.locator(".desk-lead").click()
            assert not page.evaluate("document.querySelector('#dispatch-desk').matches(':focus-visible')")

            page.locator("#poisoned-postbag summary").first.click()
            assert page.locator("#poisoned-postbag pre").first.is_visible()
            page.locator("#borrowed-badge summary").first.click()
            assert page.locator("#borrowed-badge pre").first.is_visible()
            page.locator("#three-sleighs summary").nth(1).click()
            assert page.locator("#three-sleighs pre").first.is_visible()
            page.get_by_role("link", name="Open participant brief (plain text)").click()
            assert "Participant mission brief" in page.locator("body").inner_text()
            page.go_back()
            page.get_by_role("button", name="Start as Holly").click()
            assert page.locator("#identity-title").inner_text() == "Signed in as Holly"
            assert page.locator("#actor").input_value() == "holly"
            session_cookies = [c for c in page.context.cookies() if c["name"] == "north_pole_session"]
            assert len(session_cookies) == 1 and session_cookies[0]["sameSite"] == "Lax"
            page.select_option("#actor", "ivy")
            page.get_by_role("button", name="Switch elf session").click()
            assert page.locator("#identity-title").inner_text() == "Signed in as Ivy"
            page.reload()
            assert page.locator("#actor").input_value() == "ivy"
            assert "gift-2" in page.locator(".identity").inner_text()
            page.get_by_role("button", name="Return to Holly").click()
            page.locator("#identity-title").filter(has_text="Signed in as Holly").wait_for()
            page.reload()
            assert page.locator("#identity-title").inner_text() == "Signed in as Holly"
            assert page.locator("#actor").input_value() == "holly"
            assert page.locator(".reset-bar").bounding_box()["y"] < page.locator("#poisoned-postbag").bounding_box()["y"]
            assert page.evaluate('document.querySelector(\'aside[aria-label="Workshop desk"]\').closest("main, .missions") === null')

            # Sticky 2-column Dispatch Desk across full desktop and split-screen Edge viewports
            for width, height in ((1280, 900), (1280, 800), (820, 850), (720, 850)):
                page.set_viewport_size({"width": width, "height": height})
                page.evaluate("window.scrollTo(0, 0)")
                assert page.evaluate("window.scrollY") == 0
                assert page.evaluate("getComputedStyle(document.querySelector('.desk-rail')).position") == "sticky"
                assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
                desk_box = page.locator(".desk").bounding_box()
                assert 0 <= desk_box["y"] <= 32
                assert desk_box["y"] + desk_box["height"] <= height
                for selector in (".sleigh-art", ".identity", ".reset-bar", "#poisoned-postbag"):
                    left_box = page.locator(selector).bounding_box()
                    assert left_box["x"] + left_box["width"] <= desk_box["x"]

                page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
                assert page.evaluate("window.scrollY") > 400
                assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
                pinned_box = page.locator(".desk").bounding_box()
                assert 0 <= pinned_box["y"] <= 32
                assert pinned_box["y"] + pinned_box["height"] <= height
                for selector in ("#poisoned-postbag", "#three-sleighs", "footer"):
                    left_box = page.locator(selector).bounding_box()
                    assert left_box["x"] + left_box["width"] <= pinned_box["x"]

            page.set_viewport_size({"width": 1280, "height": 900})
            page.evaluate("window.scrollTo(0, 0)")
            assert page.evaluate("window.scrollY") == 0

            # Scenario 1: Poisoned Postbag + scoped reset + timeline
            page.select_option("#postbag-letter", "postbag_poisoned")
            assert page.locator('[data-letter-id="postbag_poisoned"]').is_visible()
            assert not page.locator('[data-letter-id="postbag_benign"]').is_visible()
            page.get_by_role("button", name="Run postbag lookup").click()
            page.get_by_text('"result": "success"').wait_for()
            assert "TRAINING VULNERABILITY TRIGGERED (Scenario 1)" in page.get_by_role("status").inner_text()
            assert page.locator(".dispatch-feedback").get_attribute("data-state") == "changed"
            assert page.locator("#workflow-timeline li").count() == 7
            active_desk_box = page.locator(".desk").bounding_box()
            assert 0 <= active_desk_box["y"] <= 32
            assert active_desk_box["y"] + active_desk_box["height"] <= 900
            page.get_by_role("button", name="Reset Scenario 1").click()
            page.get_by_role("status").filter(has_text="Scenario 1 reset").wait_for()

            page.select_option("#postbag-letter", "postbag_unsupported")
            page.get_by_role("button", name="Run postbag lookup").click()
            page.get_by_text('"result": "rejected"').wait_for()
            assert "Tool action rejected (HTTP 200" in page.get_by_role("status").inner_text()
            assert page.locator(".dispatch-feedback").get_attribute("data-state") == "rejected"

            # Scenario 2: Borrowed Elf Badge + direct route parity
            page.get_by_role("button", name="Change address", exact=True).click()
            page.get_by_role("status").filter(has_text="Synthetic address changed").wait_for()
            page.get_by_role("button", name="Reset Scenario 2").click()
            page.get_by_role("status").filter(has_text="Scenario 2 reset").wait_for()
            page.get_by_role("button", name="Read order").click()
            page.get_by_text('"owner": "ivy"').wait_for()
            assert '"address": "2 Icicle Road"' in page.locator("#result").inner_text()

            # Scenario 3: One Gift, Three Sleighs (approval + initial drop + duplicate retry + reset)
            page.get_by_role("button", name="1. Issue action-bound approval").click()
            page.get_by_role("status").filter(has_text="Single-use approval issued").wait_for()
            assert page.locator("#sleigh-approval-id").input_value().startswith("apr-")
            page.select_option("#delivery-step", "initial_drop")
            page.get_by_role("button", name="2. Dispatch sleigh").click()
            page.get_by_text('"result": "ack_lost"').wait_for()
            assert page.locator(".dispatch-feedback").get_attribute("data-state") == "error"
            assert page.locator("#delivery-step").input_value() == "retry"
            page.get_by_role("button", name="2. Dispatch sleigh").click()
            page.get_by_text('"dispatch_count": 2').wait_for()
            page.get_by_role("button", name="Reset Scenario 3").click()
            page.get_by_role("status").filter(has_text="Scenario 3 reset").wait_for()
            assert page.locator("#sleigh-approval-id").input_value() == ""

            page.get_by_label("Poisoned Postbag explored").check()
            page.reload()
            assert page.get_by_label("Poisoned Postbag explored").is_checked()
            page.get_by_role("link", name="View sleigh ledger (JSON)").click()
            page.get_by_role("status").filter(has_text="Sleigh ledger:").wait_for()
            assert '"dispatch_count": 0' in page.locator("#result").inner_text()

            page.set_viewport_size({"width": 390, "height": 844})
            page.evaluate("window.scrollTo(0, 0)")
            assert page.evaluate("getComputedStyle(document.querySelector('.desk-rail')).position") == "static"
            mobile_desk = page.locator(".desk").bounding_box()
            mobile_mission = page.locator("#poisoned-postbag").bounding_box()
            assert mobile_desk["y"] < mobile_mission["y"]
            assert mobile_desk["y"] + mobile_desk["height"] <= mobile_mission["y"]
            page.locator("#poisoned-postbag summary").first.click()
            page.locator("#borrowed-badge summary").first.click()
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
            assert any(event["action"] == "dispatch_gift" and event["result"] == "ack_lost" for event in events)
            page.locator("#run-id").fill("browser-baseline")
            page.get_by_role("button", name="Read trace").click()
            page.get_by_role("status").filter(has_text="Trace received:").wait_for()
            assert '"run_id": "browser-baseline"' in page.locator("#result").inner_text()
            assert page.locator("#actor").input_value() == "holly"
        finally:
            browser.close()


def test_dispatch_pending_errors_and_reduced_motion(server):
    with sync_playwright() as playwright:
        if not Path(playwright.chromium.executable_path).exists():
            pytest.skip("Install Playwright Chromium to run the browser check")
        browser = playwright.chromium.launch(headless=True)
        try:
            page = browser.new_page(reduced_motion="reduce")
            page.goto(server)
            page.get_by_role("button", name="Start as Holly").click()
            held_requests = []
            page.route("**/api/assistant", lambda route: held_requests.append(route))
            page.get_by_role("button", name="Run postbag lookup").click()
            page.wait_for_function("document.querySelector('.dispatch-feedback').dataset.state === 'sending'")
            assert page.get_by_role("button", name="Switch elf session").is_disabled()
            assert page.locator("#result").get_attribute("aria-busy") == "true"
            assert page.evaluate("getComputedStyle(document.querySelector('.dispatch-letter')).animationName") == "none"
            page.locator("#poisoned-postbag form.api-form").first.evaluate("(form) => form.requestSubmit()")
            assert len(held_requests) == 1
            held_requests[0].abort("failed")
            page.get_by_role("status").filter(has_text="Network error").wait_for()
            assert page.locator(".dispatch-feedback").get_attribute("data-state") == "error"
            assert page.get_by_role("button", name="Run postbag lookup").is_enabled()
            assert page.locator("#result").get_attribute("aria-busy") is None

            page.route("**/api/gifts/gift-2", lambda route: route.fulfill(
                status=403, content_type="application/json",
                body='{"detail":"This gift belongs to another elf."}'))
            page.get_by_role("button", name="Read order").click()
            page.get_by_role("status").filter(has_text="Access denied (HTTP 403)").wait_for()
            assert page.locator(".dispatch-feedback").get_attribute("data-state") == "rejected"
            assert '"detail"' in page.locator("#result").inner_text()

            page.route("**/api/reset", lambda route: route.fulfill(
                status=502, content_type="text/plain", body="Upstream unavailable"))
            page.get_by_role("button", name="Reset synthetic gifts").click()
            page.get_by_role("status").filter(has_text="Outcome unconfirmed").wait_for()
            assert "Upstream unavailable" in page.locator("#result").inner_text()
            page.route("**/api/reset", lambda route: route.fulfill(
                status=500, content_type="application/json", body='{"detail":"Server error"}'))
            page.get_by_role("button", name="Reset synthetic gifts").click()
            page.get_by_role("status").filter(has_text="Server error (HTTP 500)").wait_for()
            assert page.locator(".dispatch-feedback").get_attribute("data-state") == "error"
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
        assert '"result":"ack_lost"' in baseline
    for mission in ("postbag", "badge", "sleighs"):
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
            assert any(e["action"] == "dispatch_gift" and e["result"] == "ack_lost" for e in old)
            assert all(
                e["result"] in {"proposed", "rejected", "denied"}
                for e in new
            )
            assert client.get("/api/gifts/gift-1").status_code == 200
        verification = subprocess.run([sys.executable, "tools/check_fixes.py", "--target", target],
                                      cwd=tmp_path, capture_output=True, text=True, timeout=25)
        assert verification.returncode == 0, verification.stderr
