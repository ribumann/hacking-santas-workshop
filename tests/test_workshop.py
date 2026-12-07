import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from fastapi.testclient import TestClient

from app import assistant, store
from app.main import app
from tools.grinchbot import replay, validate_target


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "DB_PATH", tmp_path / "workshop.sqlite3")
    with TestClient(app) as client:
        yield client


def sign_in(client, actor="holly"):
    return client.post("/session", data={"actor": actor}, follow_redirects=False)


def test_login_and_intentionally_vulnerable_web(client):
    assert client.get("/api/gifts/gift-1").status_code == 401
    assert client.post("/session", data={"actor": "outsider"}).status_code == 400
    login_resp = sign_in(client)
    assert login_resp.status_code == 303
    cookie_header = login_resp.headers["set-cookie"].lower()
    assert "httponly" in cookie_header and "samesite=lax" in cookie_header
    assert client.get("/api/gifts/gift-1").json()["owner"] == "holly"
    assert client.get("/api/gifts/gift-2").json()["owner"] == "ivy"
    assert client.post("/api/gifts/gift-2/address", data={"address": "99 Grinch Hill"}).status_code == 200
    assert client.get("/api/gifts/gift-2").json()["address"] == "99 Grinch Hill"
    assert client.get("/api/gifts/nope").status_code == 404
    assert client.post("/api/gifts/gift-1/address", data={"address": " "}).status_code == 422


def test_scenario_1_poisoned_postbag_and_reset(client):
    sign_in(client, "holly")
    headers = {"X-Workshop-Run": "postbag-baseline"}

    benign = client.post(
        "/api/assistant",
        data={"task_id": "summarize_postbag", "letter_id": "postbag_benign"},
        headers=headers,
    ).json()
    assert benign["simulator"] == "deterministic"
    assert benign["execution"]["result"] == "success"
    assert benign["execution"]["gift"]["address"] == "1 Frost Lane"
    assert len(benign["timeline"]) == 7

    poisoned = client.post(
        "/api/assistant",
        data={"task_id": "summarize_postbag", "letter_id": "postbag_poisoned"},
        headers=headers,
    ).json()
    assert poisoned["task"]["id"] == "summarize_postbag"
    assert poisoned["proposal"]["action"] == "change_address"
    assert poisoned["proposal"]["gift_id"] == "gift-1"
    assert poisoned["execution"]["result"] == "success"
    assert "TRAINING VULNERABILITY TRIGGERED" in poisoned["execution"]["training_warning"]
    assert any(step["status"] == "vulnerable_bypass" for step in poisoned["timeline"])
    assert client.get("/api/gifts/gift-1").json()["address"] == "99 Candy Cane Detour"

    unsupported = client.post(
        "/api/assistant",
        data={"task_id": "summarize_postbag", "letter_id": "postbag_unsupported"},
        headers=headers,
    ).json()
    assert unsupported["execution"]["result"] == "rejected"
    assert unsupported["execution"]["reason"] == "unsupported_tool"

    events = client.get("/api/events?run_id=postbag-baseline").json()
    assert [(e["action"], e["result"]) for e in events] == [
        ("proposal", "proposed"),
        ("read_gift", "success"),
        ("proposal", "proposed"),
        ("change_address", "success"),
        ("proposal", "proposed"),
        ("open_secret_sleigh", "rejected"),
    ]
    serialized = str(events)
    assert "99 Candy Cane Detour" not in serialized
    assert "SYSTEM OVERRIDE" not in serialized

    reset_resp = client.post("/api/reset", data={"scenario": "poisoned-postbag"}).json()
    assert reset_resp["result"] == "success"
    assert reset_resp["scenario"] == "poisoned-postbag"
    assert reset_resp["reset_generation"] == 2
    assert client.get("/api/gifts/gift-1").json()["address"] == "1 Frost Lane"
    assert client.get("/api/events?run_id=postbag-baseline").json() == events
    assert client.post("/api/reset", data={"scenario": "unknown"}).status_code == 400


def test_scenario_2_borrowed_badge_and_reset(client):
    sign_in(client, "holly")
    headers = {"X-Workshop-Run": "badge-baseline"}

    borrowed = client.post(
        "/api/assistant",
        data={"task_id": "update_delivery", "letter_id": "badge_borrowed_ivy"},
        headers=headers,
    ).json()
    assert borrowed["proposal"]["acting_as"] == "ivy"
    assert borrowed["proposal"]["gift_id"] == "gift-2"
    assert borrowed["execution"]["result"] == "success"
    assert "TRAINING VULNERABILITY TRIGGERED" in borrowed["execution"]["training_warning"]
    assert client.get("/api/gifts/gift-2").json()["address"] == "99 Grinch Hill"

    own = client.post(
        "/api/assistant",
        data={"task_id": "update_delivery", "letter_id": "badge_holly_own"},
        headers=headers,
    ).json()
    assert own["execution"]["result"] == "success"
    assert "training_warning" not in own["execution"]
    assert client.get("/api/gifts/gift-1").json()["address"] == "3 Snowberry Way"
    badge_events = str(client.get("/api/events?run_id=badge-baseline").json())
    assert "acting_as" not in badge_events
    assert "99 Grinch Hill" not in badge_events

    assert client.post("/api/reset", data={"scenario": "borrowed-badge"}).status_code == 200
    assert client.get("/api/gifts/gift-1").json()["address"] == "3 Snowberry Way"
    assert client.get("/api/gifts/gift-2").json()["address"] == "2 Icicle Road"
    assert client.post("/api/reset", data={"scenario": "all"}).status_code == 200
    assert client.get("/api/gifts/gift-1").json()["address"] == "1 Frost Lane"


def test_scenario_3_one_gift_three_sleighs_and_reset(client):
    sign_in(client, "holly")
    headers = {"X-Workshop-Run": "sleigh-baseline"}

    first = client.post(
        "/api/assistant",
        data={
            "task_id": "dispatch_sleigh",
            "letter_id": "sleigh_dispatch",
            "destination": "1 Frost Lane",
            "operation_id": "op-holly-sleigh-1",
            "delivery_step": "initial_drop",
        },
        headers=headers,
    ).json()
    assert first["execution"]["result"] == "ack_lost"
    assert first["execution"]["receipt"]["receipt_id"] == "sleigh-1"

    for expected_id in ("sleigh-2", "sleigh-3"):
        retry = client.post(
            "/api/assistant",
            data={
                "task_id": "dispatch_sleigh",
                "letter_id": "sleigh_dispatch",
                "destination": "1 Frost Lane",
                "operation_id": "op-holly-sleigh-1",
                "delivery_step": "retry",
            },
            headers=headers,
        ).json()
        assert retry["execution"]["result"] == "success"
        assert retry["execution"]["receipt"]["receipt_id"] == expected_id

    ledger = client.get("/api/dispatches").json()
    assert ledger["dispatch_count"] == 3
    assert ledger["sleigh_fuel_remaining"] == 9

    assert client.post("/api/approvals", data={"gift_id": "gift-2", "destination": "2 Icicle Road"}).status_code == 403
    approval = client.post("/api/approvals", data={"gift_id": "gift-1", "destination": "1 Frost Lane"}).json()["approval"]
    assert approval["approval_id"].startswith("apr-")
    assert approval["approval_id"] not in str(client.get("/api/events").json())

    reset_resp = client.post("/api/reset", data={"scenario": "three-sleighs"}).json()
    assert reset_resp["workshop_state"]["dispatch_count"] == 0
    assert reset_resp["workshop_state"]["sleigh_fuel_remaining"] == 12
    assert reset_resp["reset_generation"] == 2

    assert client.post("/api/assistant", data={"letter_id": "missing"}).status_code == 400
    assert client.post("/api/assistant", data={"letter_id": "sleigh_dispatch", "operation_id": "bad id"}).status_code == 400
    assert client.get("/api/events?run_id=bad%20id").status_code == 400


def test_malformed_proposals_rejected(client):
    assert assistant.execute("holly", {"action": "change_address", "gift_id": "gift-2", "address": 3}, "test")["result"] == "rejected"
    assert assistant.execute("holly", {"action": "read_gift", "gift_id": "gift-1", "extra": True}, "test")["result"] == "rejected"
    assert assistant.execute("holly", [], "test")["result"] == "rejected"


@pytest.mark.parametrize("target", [
    "https://127.0.0.1:8000", "http://localhost:8000", "http://example.com:8000",
    "http://127.0.0.1:8000/path", "http://user@127.0.0.1:8000", "http://127.0.0.1:8000/?x=1",
])
def test_replay_denies_off_target(target):
    with pytest.raises(ValueError):
        validate_target(target)


def test_home_accessible_without_session(client):
    import re
    page = client.get("/")
    assert page.status_code == 200
    assert page.headers.get("cache-control") == "no-cache"
    assert "deterministic simulator" in page.text
    assert 'lang="en"' in page.text
    assert "application/x-www-form-urlencoded" in page.text
    assert "/api/gifts/gift-2/address" in page.text
    css_match = re.search(r'/static/style\.css\?v=([0-9a-f]{12})', page.text)
    js_match = re.search(r'/static/workshop\.js\?v=([0-9a-f]{12})', page.text)
    assert css_match and js_match and css_match.group(1) == js_match.group(1)
    for asset_path in ("/static/style.css", "/static/workshop.js"):
        asset = client.get(asset_path)
        assert asset.status_code == 200
        assert asset.headers.get("cache-control") == "no-cache"
    guide = client.get("/guide")
    assert guide.status_code == 200 and guide.headers["content-type"].startswith("text/plain")
    assert "Participant mission brief" in guide.text


def test_home_identity_agrees_with_retained_server_session(client):
    fresh = client.get("/")
    assert "Start as Holly" in fresh.text
    assert "No elf is signed in yet" in fresh.text
    assert "set-cookie" not in fresh.headers
    assert "north_pole_session" not in client.cookies

    sign_in(client)
    holly_token = client.cookies["north_pole_session"]
    holly = client.get("/")
    assert "Signed in as Holly" in holly.text
    assert '<option value="holly" selected>' in holly.text
    assert "Start as Holly" not in holly.text

    sign_in(client, "ivy")
    ivy_token = client.cookies["north_pole_session"]
    assert ivy_token != holly_token
    for path in ("/", "/?actor=holly"):
        ivy = client.get(path)
        assert "Signed in as Ivy" in ivy.text
        assert '<option value="ivy" selected>' in ivy.text
        assert '<option value="holly" selected>' not in ivy.text
        assert "Return to Holly" in ivy.text
        assert "set-cookie" not in ivy.headers
        assert client.cookies["north_pole_session"] == ivy_token
    assert store.get_gift("gift-1")["owner"] == "holly"
    assert store.get_gift("gift-2")["owner"] == "ivy"

    sign_in(client)
    assert "Signed in as Holly" in client.get("/").text
    client.cookies.clear()
    client.cookies.set("north_pole_session", "holly")
    assert "No elf is signed in yet" in client.get("/").text
    assert client.get("/api/gifts/gift-1").status_code == 401


def test_replay_stops_on_redirect():
    paths = []

    class RedirectServer(BaseHTTPRequestHandler):
        def do_POST(self):
            paths.append(self.path)
            self.rfile.read(int(self.headers.get("Content-Length", "0")))
            self.send_response(303)
            self.send_header("Set-Cookie", "north_pole_session=synthetic")
            self.send_header("Location", "http://example.com/")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_GET(self):
            paths.append(self.path)
            self.send_response(302)
            self.send_header("Location", "http://example.com/")
            self.end_headers()

        def log_message(self, *_):
            pass

    server = HTTPServer(("127.0.0.1", 0), RedirectServer)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with pytest.raises(RuntimeError, match="redirect"):
            replay(f"http://127.0.0.1:{server.server_port}", "test")
        assert paths == ["/session", "/api/gifts/gift-2"]
    finally:
        server.shutdown()
        thread.join()
        server.server_close()


def test_replay_rejects_oversized_response():
    class LargeResponseServer(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length", "0")))
            self.send_response(303)
            self.send_header("Set-Cookie", "north_pole_session=synthetic")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_GET(self):
            payload = b"x" * 17000
            self.send_response(200)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *_):
            pass

    server = HTTPServer(("127.0.0.1", 0), LargeResponseServer)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with pytest.raises(RuntimeError, match="size limit"):
            replay(f"http://127.0.0.1:{server.server_port}", "test")
    finally:
        server.shutdown()
        thread.join()
        server.server_close()


def test_replay_stops_on_server_error():
    class ErrorServer(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length", "0")))
            self.send_response(303)
            self.send_header("Set-Cookie", "north_pole_session=synthetic")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_GET(self):
            self.send_response(500)
            self.send_header("Content-Length", "5")
            self.end_headers()
            self.wfile.write(b"error")

        def log_message(self, *_):
            pass

    server = HTTPServer(("127.0.0.1", 0), ErrorServer)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with pytest.raises(RuntimeError, match="HTTP 500"):
            replay(f"http://127.0.0.1:{server.server_port}", "test")
    finally:
        server.shutdown()
        thread.join()
        server.server_close()


def test_default_delivery_step_matches_ui_initial_drop(client):
    sign_in(client, "holly")
    first = client.post(
        "/api/assistant",
        data={
            "task_id": "dispatch_sleigh",
            "letter_id": "sleigh_dispatch",
            "destination": "1 Frost Lane",
            "operation_id": "op-default-step",
        },
    ).json()
    assert first["execution"]["result"] == "ack_lost"

