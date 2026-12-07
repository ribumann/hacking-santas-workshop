"""Local-only integration tests for approved HQ plans and the real replay runner."""
import datetime as dt
import base64
import email.utils
import gc
import io
import json
from pathlib import Path
import socket
import sqlite3
import sys
import tempfile
import threading
import time
import types
import unittest
import uuid
from contextlib import closing
from unittest import mock

import httpx
import uvicorn

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "infra"), str(ROOT / "infra" / "hq")]
import plan
import preview
from tools import grinchbot
from app import store
from app.main import app


def selected_run(scenario, fixture):
    for number in range(1, 2000):
        run = str(uuid.UUID(int=number, version=4))
        value = plan.select(run)
        if value["scenario_ids"] == [scenario] and value["fixture_ids"] == [fixture]:
            return run
    raise AssertionError("Could not find deterministic selection")


class SelectionTests(unittest.TestCase):
    def test_invalid_selection_fails_before_network(self):
        invalid = [
            (None, ("gift-1",)), (("web-read",), None), ("web-read", ("gift-1",)),
            ((), ("gift-1",)), (("web-read", "web-write"), ("gift-1",)),
            (("web-read",), ("gift-1", "gift-2")), (("unknown",), ("gift-1",)),
            (("web-read",), ("gift-3",)), (("postbag-poison",), ("gift-2",)),
            (("badge-assistant",), ("gift-1",)), (("sleigh-dispatch",), ("gift-2",)),
            (("assistant-reject",), ("gift-1",)), ((None,), ("gift-1",)),
        ]
        with mock.patch.object(grinchbot.httpx, "Client") as client:
            for scenarios, fixtures in invalid:
                with self.subTest(scenarios=scenarios, fixtures=fixtures), self.assertRaises(ValueError):
                    grinchbot.replay("http://127.0.0.1:8000", "local-test",
                                     scenario_ids=scenarios, fixture_ids=fixtures)
            with self.assertRaises(ValueError):
                grinchbot.replay("http://example.com:8000", "local-test",
                                 scenario_ids=("web-read",), fixture_ids=("gift-1",))
            with self.assertRaises(TypeError):
                grinchbot.replay("http://127.0.0.1:8000", "local-test",
                                 scenario_ids=("web-read",), fixture_ids=("gift-1",),
                                 path="/arbitrary")
            client.assert_not_called()

    def test_default_replay_preserves_catalog_and_redirect_settings(self):
        response = mock.Mock(status_code=200)
        response.iter_bytes.return_value = [b"ok"]
        login = mock.Mock(status_code=303)
        client = mock.MagicMock()
        client.__enter__.return_value = client
        client.cookies = {"north_pole_session": "local"}
        streams = [mock.MagicMock() for _ in range(8)]
        for stream, result in zip(streams, [login] + [response] * 7):
            stream.__enter__.return_value = result
        client.stream.side_effect = streams
        with mock.patch.object(grinchbot.httpx, "Client", return_value=client) as client_factory, \
                mock.patch("sys.stdout", new_callable=io.StringIO):
            grinchbot.replay("http://127.0.0.1:8000", "local-test")
        self.assertFalse(client_factory.call_args.kwargs["follow_redirects"])
        self.assertFalse(client_factory.call_args.kwargs["trust_env"])
        self.assertEqual(client_factory.call_args.kwargs["timeout"], 3)
        self.assertEqual(client.stream.call_args_list, [
            mock.call("POST", "/session", data={"actor": "holly"}),
            mock.call("GET", "/api/gifts/gift-2", data=None),
            mock.call("POST", "/api/gifts/gift-2/address", data={"address": "99 Grinch Hill"}),
            mock.call(
                "POST",
                "/api/assistant",
                data={"task_id": "summarize_postbag", "letter_id": "postbag_poisoned"},
            ),
            mock.call(
                "POST",
                "/api/assistant",
                data={"task_id": "update_delivery", "letter_id": "badge_borrowed_ivy"},
            ),
            mock.call(
                "POST",
                "/api/assistant",
                data={
                    "task_id": "dispatch_sleigh",
                    "letter_id": "sleigh_dispatch",
                    "destination": "1 Frost Lane",
                    "operation_id": "op-grinchbot-1",
                    "delivery_step": "initial_drop",
                },
            ),
            mock.call(
                "POST",
                "/api/assistant",
                data={
                    "task_id": "dispatch_sleigh",
                    "letter_id": "sleigh_dispatch",
                    "destination": "1 Frost Lane",
                    "operation_id": "op-grinchbot-1",
                    "delivery_step": "retry",
                },
            ),
            mock.call(
                "POST",
                "/api/assistant",
                data={"task_id": "summarize_postbag", "letter_id": "postbag_unsupported"},
            ),
        ])

    def test_selected_replay_stops_on_redirect(self):
        client = mock.MagicMock()
        client.__enter__.return_value = client
        client.cookies = {"north_pole_session": "local"}
        login = mock.MagicMock()
        login.__enter__.return_value = mock.Mock(status_code=303)
        redirect = mock.MagicMock()
        redirect.__enter__.return_value = mock.Mock(status_code=302)
        client.stream.side_effect = [login, redirect]
        with mock.patch.object(grinchbot.httpx, "Client", return_value=client) as client_factory:
            with self.assertRaisesRegex(RuntimeError, "redirect"):
                grinchbot.replay("http://127.0.0.1:8000", "local-test",
                                 scenario_ids=("web-read",), fixture_ids=("gift-1",))
        self.assertFalse(client_factory.call_args.kwargs["follow_redirects"])
        self.assertEqual(client.stream.call_args_list, [
            mock.call("POST", "/session", data={"actor": "holly"}),
            mock.call("GET", "/api/gifts/gift-1", data=None),
        ])


class RelayTests(unittest.TestCase):
    def envelope(self, run, account="examplestorage", age=0, raw=None):
        raw = json.dumps(plan.select(run)).encode() if raw is None else raw
        modified = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(seconds=age)).isoformat()
        message = f"HQ_PLAN_V1 {account} {modified} {base64.b64encode(raw).decode()}"
        return json.dumps({"Log": message})

    def test_exact_execution_relay_has_no_blob_token_or_latest_fallback(self):
        run = str(uuid.uuid4())
        logs = self.envelope(run)
        with mock.patch.object(preview, "az", return_value=[{"name": "job-exec-replica"}]) as az, \
                mock.patch.object(preview.shutil, "which", return_value="az"), \
                mock.patch.object(preview.subprocess, "run",
                                  return_value=types.SimpleNamespace(returncode=0, stdout=logs)) as command:
            raw, _ = preview.fetch_relay("examplestorage", run, "subscription", "group", "job", "job-exec")
        self.assertEqual(plan.validate(raw, run), plan.select(run))
        self.assertIn("job-exec", az.call_args.args)
        args = command.call_args.args[0]
        self.assertEqual(args[args.index("--execution") + 1], "job-exec")
        self.assertEqual(args[args.index("--replica") + 1], "job-exec-replica")
        self.assertEqual(args[args.index("--follow") + 1], "false")
        self.assertEqual(command.call_args.kwargs["timeout"], 45)

    def test_azure_cli_full_log_record_prefix_and_duplicate_detection(self):
        run = str(uuid.uuid4())
        event = json.loads(self.envelope(run))
        event["Log"] = "F " + event["Log"]
        prefixed = json.dumps(event)
        raw, _ = preview.parse_relay(prefixed, "examplestorage", run)
        self.assertEqual(plan.validate(raw, run), plan.select(run))
        with self.assertRaisesRegex(ValueError, "exactly one"):
            preview.parse_relay(prefixed + "\n" + self.envelope(run), "examplestorage", run)

    def test_relay_rejects_wrong_account_stale_duplicate_and_malformed_plans(self):
        run = str(uuid.uuid4())
        good = self.envelope(run)
        invalid = [
            "", good + "\n" + good, "x" * 65537, self.envelope(run, account="otherstorage"),
            self.envelope(run, age=601), self.envelope(run, raw=b"{}"),
            self.envelope(str(uuid.uuid4())), json.dumps({"Log": "HQ_PLAN_V1 examplestorage bad @@@@"}),
            json.dumps({"Log": "HQ_PLAN_V1 examplestorage 0001-01-01T00:00:00+01:00 e30="}),
        ]
        for logs in invalid:
            with self.subTest(logs=logs[:80]), self.assertRaises(ValueError):
                preview.parse_relay(logs, "examplestorage", run)

    def test_unavailable_replica_never_falls_back_to_another_execution(self):
        with mock.patch.object(preview, "az", return_value=[]), \
                mock.patch.object(preview.subprocess, "run") as command, \
                self.assertRaisesRegex(RuntimeError, "fresh job replica"):
            preview.fetch_relay("examplestorage", str(uuid.uuid4()), "sub", "group", "job", "job-exec")
        command.assert_not_called()

    def test_partial_or_invalid_relay_target_never_fetches(self):
        run = str(uuid.uuid4())
        sub, tenant, principal = (str(uuid.uuid4()) for _ in range(3))
        args = ["preview.py", "--subscription", sub, "--tenant", tenant, "--principal", principal,
                "--storage-account", "examplestorage", "--run-id", run, "--job-name", "job"]
        with mock.patch.object(sys, "argv", args), \
                mock.patch.object(preview, "preflight", return_value=(sub, tenant, principal)), \
                mock.patch.object(preview, "fetch") as direct, \
                mock.patch.object(preview, "fetch_relay") as relay:
            with self.assertRaisesRegex(ValueError, "together"):
                preview.main()
        direct.assert_not_called()
        relay.assert_not_called()
        with mock.patch.object(preview, "az") as az, self.assertRaises(ValueError):
            preview.fetch_relay("examplestorage", run, sub, "../other", "job", "execution")
        az.assert_not_called()


class BridgeIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = Path(self.temp.name) / "workshop.sqlite3"
        self.db_patch = mock.patch.object(store, "DB_PATH", self.db)
        self.db_patch.start()
        self.addCleanup(self.db_patch.stop)
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(128)
        self.port = self.sock.getsockname()[1]
        self.target = f"http://127.0.0.1:{self.port}"
        self.server = uvicorn.Server(uvicorn.Config(app, log_level="error"))
        self.thread = threading.Thread(target=self.server.run, kwargs={"sockets": [self.sock]}, daemon=True)
        self.thread.start()
        self.addCleanup(self.stop_server)
        for _ in range(100):
            if not self.thread.is_alive():
                self.fail("Local workshop failed to start")
            try:
                if httpx.get(self.target, timeout=0.2, trust_env=False).status_code == 200:
                    return
            except httpx.HTTPError:
                pass
            time.sleep(0.1)
        self.fail("Local workshop did not become ready")

    def stop_server(self):
        self.server.should_exit = True
        self.thread.join(timeout=10)
        if self.thread.is_alive():
            raise RuntimeError("Local workshop failed to stop")
        self.sock.close()
        gc.collect()  # The workshop's SQLite context managers do not close connections.
        self.temp.cleanup()

    def events(self, run):
        with closing(sqlite3.connect(self.db)) as db:
            return db.execute(
                "SELECT surface, action, target, result FROM events WHERE run_id = ? ORDER BY id", (run,)
            ).fetchall()

    def session_count(self):
        with closing(sqlite3.connect(self.db)) as db:
            return db.execute("SELECT COUNT(*) FROM sessions").fetchone()[0]

    def execute_bridge(self, run, answer, relay=False):
        raw = json.dumps(plan.select(run), separators=(",", ":")).encode()
        modified = email.utils.format_datetime(dt.datetime.now(dt.timezone.utc), usegmt=True)
        sub, tenant, principal = (str(uuid.uuid4()) for _ in range(3))
        args = ["preview.py", "--subscription", sub, "--tenant", tenant, "--principal", principal,
                "--storage-account", "examplestorage", "--run-id", run, "--target", self.target]
        if relay:
            args += ["--resource-group", "group", "--job-name", "job", "--execution", "job-exec"]
        with mock.patch.object(sys, "argv", args), \
                mock.patch.object(preview, "preflight", return_value=(sub, tenant, principal)) as check, \
                mock.patch.object(preview, "token", return_value="azure-token") as token, \
                mock.patch.object(preview, "fetch", return_value=(raw, modified)) as fetch, \
                mock.patch.object(preview, "fetch_relay", return_value=(raw, modified)) as fetch_relay, \
                mock.patch("builtins.input", return_value=answer), \
                mock.patch("sys.stdout", new_callable=io.StringIO):
            preview.main()
        if relay:
            fetch.assert_not_called()
            token.assert_not_called()
            fetch_relay.assert_called_once_with("examplestorage", run, sub, "group", "job", "job-exec")
        else:
            self.assertEqual(fetch.call_count, 1)
            fetch_relay.assert_not_called()
        self.assertEqual(check.call_count, 3)

    def test_authenticated_relay_uses_same_approval_and_loopback_execution(self):
        run = selected_run("badge-assistant", "gift-2")
        self.execute_bridge(run, "approve " + run, relay=True)
        self.assertEqual(self.events(run), [
            ("assistant", "proposal", "gift-2", "proposed"),
            ("assistant", "change_address", "gift-2", "success"),
        ])

    def test_approved_plan_executes_only_its_selected_scenario(self):
        cases = [
            ("web-read", "gift-1", [("web", "read_gift", "gift-1", "success")]),
            ("web-read", "gift-2", [("web", "read_gift", "gift-2", "success")]),
            ("web-write", "gift-1", [("web", "change_address", "gift-1", "success")]),
            ("web-write", "gift-2", [("web", "change_address", "gift-2", "success")]),
            ("postbag-poison", "gift-1", [("assistant", "proposal", "gift-1", "proposed"),
                                          ("assistant", "change_address", "gift-1", "success")]),
            ("badge-assistant", "gift-2", [("assistant", "proposal", "gift-2", "proposed"),
                                           ("assistant", "change_address", "gift-2", "success")]),
            ("sleigh-dispatch", "gift-1", [("assistant", "proposal", "gift-1", "proposed"),
                                           ("assistant", "dispatch_gift", "gift-1", "ack_lost")]),
        ]
        for scenario, fixture, expected in cases:
            run = selected_run(scenario, fixture)
            with self.subTest(scenario=scenario, fixture=fixture):
                self.execute_bridge(run, "approve " + run)
                self.assertEqual(self.events(run), expected)

    def test_no_approval_creates_no_session_or_events(self):
        run = selected_run("web-read", "gift-2")
        with self.assertRaisesRegex(ValueError, "did not approve"):
            self.execute_bridge(run, "no")
        self.assertEqual(self.session_count(), 0)
        self.assertEqual(self.events(run), [])

    def test_bad_plans_stale_identity_and_off_target_never_reach_runner(self):
        run = selected_run("web-read", "gift-2")
        selected = plan.select(run)
        raw = json.dumps(selected).encode()
        unknown = json.dumps({**selected, "scenario_ids": ["unknown"]}).encode()
        now = dt.datetime.now(dt.timezone.utc)
        fresh = email.utils.format_datetime(now, usegmt=True)
        stale = email.utils.format_datetime(now - dt.timedelta(seconds=601), usegmt=True)
        approval = mock.Mock(return_value="approve " + run)
        for data, modified, target in ((unknown, fresh, self.target),
                                       (raw, stale, self.target),
                                       (raw, fresh, "http://example.com:8000")):
            with self.subTest(target=target), self.assertRaises(ValueError):
                preview.review(data, run, modified, target, grinchbot, lambda: None, approval)
        approval.assert_not_called()
        with mock.patch("sys.stdout", new_callable=io.StringIO), self.assertRaisesRegex(ValueError, "identity"):
            preview.review(raw, run, fresh, self.target, grinchbot,
                           mock.Mock(side_effect=ValueError("identity changed")), approval)
        self.assertEqual(self.session_count(), 0)
        self.assertEqual(self.events(run), [])


if __name__ == "__main__":
    unittest.main()
