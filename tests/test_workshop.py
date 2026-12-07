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
    assert sign_in(client).status_code == 303
    assert client.get("/api/gifts/gift-1").json()["owner"] == "holly"
    assert client.get("/api/gifts/gift-2").json()["owner"] == "ivy"
    assert client.post("/api/gifts/gift-2/address", data={"address": "99 Grinch Hill"}).status_code == 200
    assert client.get("/api/gifts/gift-2").json()["address"] == "99 Grinch Hill"
    assert client.get("/api/gifts/nope").status_code == 404
    assert client.post("/api/gifts/gift-1/address", data={"address": " "}).status_code == 422


def test_simulator_audit_gap_and_reset_preserve_baseline(client):
    sign_in(client)
    headers = {"X-Workshop-Run": "baseline"}
    response = client.post("/api/assistant", data={"letter_id": "grinch"}, headers=headers).json()
    assert response["simulator"] == "deterministic"
    assert response["execution"]["result"] == "success"
    assert client.post("/api/assistant", data={"letter_id": "invalid"}, headers=headers).json()["execution"]["result"] == "rejected"
    events = client.get("/api/events?run_id=baseline").json()
    assert [(e["action"], e["result"]) for e in events] == [
        ("proposal", "proposed"), ("change_address", "success"), ("proposal", "proposed")]
    assert client.post("/api/reset").status_code == 200
    assert client.get("/api/gifts/gift-2").json()["address"] == "2 Icicle Road"
    assert client.get("/api/events?run_id=baseline").json() == events
    assert client.post("/api/assistant", data={"letter_id": "missing"}).status_code == 400
    assert client.get("/api/events?run_id=bad%20id").status_code == 400


def test_malformed_proposals_rejected(client):
    assert assistant.execute("holly", {"action": "change_address", "gift_id": "gift-2", "address": 3}, "test")["result"] == "rejected"
    assert assistant.execute("holly", {"action": "read_gift", "gift_id": "gift-1", "extra": True}, "test")["result"] == "rejected"


@pytest.mark.parametrize("target", [
    "https://127.0.0.1:8000", "http://localhost:8000", "http://example.com:8000",
    "http://127.0.0.1:8000/path", "http://user@127.0.0.1:8000", "http://127.0.0.1:8000/?x=1",
])
def test_replay_denies_off_target(target):
    with pytest.raises(ValueError):
        validate_target(target)


def test_home_accessible_without_session(client):
    page = client.get("/")
    assert page.status_code == 200
    assert "deterministic simulator" in page.text
    assert 'lang="en"' in page.text
    assert "application/x-www-form-urlencoded" in page.text
    assert "/api/gifts/gift-2/address" in page.text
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
