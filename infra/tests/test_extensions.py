import base64
from contextlib import closing
import datetime as dt
import email.utils
import gc
import io
import json
import pathlib
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import types
import unittest
import urllib.request
import uuid
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "hq"), str(ROOT / "soc")]
import azure_common
import plan
import preview
import soc
import job
import tools
from tools import grinchbot
from app import store, telemetry

RUN = "17f56956-08f2-4c33-8c89-e3a090ba53c1"
OTHER = "aa2bfc27-8298-4567-8106-d5582f76c8d8"


def encoded(value):
    return json.dumps(value, separators=(",", ":")).encode()


class PlanTests(unittest.TestCase):
    def test_selection_is_deterministic_and_valid(self):
        selected = plan.select(RUN)
        self.assertEqual(selected, plan.select(RUN))
        self.assertIn(selected["scenario_ids"][0], plan.SCENARIOS)
        self.assertIn(selected["fixture_ids"][0], plan.FIXTURES)
        self.assertEqual(plan.validate(encoded(selected), RUN), selected)
        runs = [str(uuid.UUID(int=i, version=4)) for i in range(1, 200)]
        postbag_plans = [plan.select(run) for run in runs if plan.select(run)["scenario_ids"] == ["postbag-poison"]]
        badge_plans = [plan.select(run) for run in runs if plan.select(run)["scenario_ids"] == ["badge-assistant"]]
        sleigh_plans = [plan.select(run) for run in runs if plan.select(run)["scenario_ids"] == ["sleigh-dispatch"]]
        self.assertTrue(postbag_plans and badge_plans and sleigh_plans)
        self.assertTrue(all(item["fixture_ids"] == ["gift-1"] for item in postbag_plans))
        self.assertTrue(all(item["fixture_ids"] == ["gift-2"] for item in badge_plans))
        self.assertTrue(all(item["fixture_ids"] == ["gift-1"] for item in sleigh_plans))

    def test_invalid_inputs_fail_closed(self):
        original = plan.select(RUN)
        mutations = [
            {"extra": "not allowed"}, {"version": True}, {"version": 1}, {"run_id": OTHER},
            {"scenario_ids": ["unknown"]}, {"scenario_ids": []},
            {"scenario_ids": ["web-read", "web-read"]}, {"fixture_ids": ["gift-3"]},
            {"fixture_ids": "gift-1"}, {"explanation": "run an arbitrary command"},
            {"scenario_ids": [None]}, {"scenario_ids": [{}]},
        ]
        for mutation in mutations:
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                plan.validate(encoded({**original, **mutation}), RUN)
        with self.assertRaises(ValueError):
            plan.validate(encoded(original) + b" " * 2048, RUN)
        with self.assertRaises(ValueError):
            plan.validate(b'{"version":1,"version":1}', RUN)
        with self.assertRaises(ValueError):
            plan.validate(b"\xff", RUN)
        with self.assertRaises(ValueError):
            plan.select("unset")
        # An allowed but different selection is still not the deterministic plan.
        altered = {**original, "scenario_ids": [next(x for x in plan.SCENARIOS if x != original["scenario_ids"][0])]}
        with self.assertRaises(ValueError):
            plan.validate(encoded(altered), RUN)

    def test_preview_requires_exact_human_approval(self):
        raw = encoded(plan.select(RUN))
        modified = email.utils.format_datetime(dt.datetime.now(dt.timezone.utc), usegmt=True)
        calls = []

        def replay(target, run_id, *, scenario_ids, fixture_ids):
            calls.append((target, run_id, scenario_ids, fixture_ids))

        runner = types.SimpleNamespace(SCENARIOS=grinchbot.SCENARIOS,
                                       validate_target=grinchbot.validate_target, replay=replay)
        with mock.patch("sys.stdout", new_callable=io.StringIO):
            with self.assertRaises(ValueError):
                preview.review(raw, RUN, modified, "http://127.0.0.1:8000", runner,
                               lambda: None, lambda _: "yes")
            self.assertEqual(calls, [])
            identity = mock.Mock()
            preview.review(raw, RUN, modified, "http://127.0.0.1:8000", runner,
                           identity, lambda _: "approve " + RUN)
            identity.assert_called_once_with()
        selected = plan.select(RUN)
        self.assertEqual(calls, [("http://127.0.0.1:8000", RUN, tuple(selected["scenario_ids"]),
                                 tuple(selected["fixture_ids"]))])

    def test_preview_rechecks_age_after_human_decision(self):
        raw = encoded(plan.select(RUN))
        modified = email.utils.format_datetime(dt.datetime.now(dt.timezone.utc), usegmt=True)
        def replay(target, run_id, *, scenario_ids, fixture_ids):
            raise AssertionError("must not execute")
        runner = types.SimpleNamespace(SCENARIOS=grinchbot.SCENARIOS,
                                       validate_target=grinchbot.validate_target, replay=replay)
        with mock.patch.object(preview, "validate_freshness", side_effect=[None, ValueError("stale")]), \
                mock.patch("sys.stdout", new_callable=io.StringIO):
            with self.assertRaises(ValueError):
                preview.review(raw, RUN, modified, "http://127.0.0.1:8000", runner,
                               lambda: None, lambda _: "approve " + RUN)

    def test_legacy_runner_is_incompatible_and_fails_closed(self):
        raw = encoded(plan.select(RUN))
        modified = email.utils.format_datetime(dt.datetime.now(dt.timezone.utc), usegmt=True)
        approval = mock.Mock()
        def replay(target, run_id):
            raise AssertionError("must not execute")
        legacy = types.SimpleNamespace(SCENARIOS=grinchbot.SCENARIOS,
                                       validate_target=grinchbot.validate_target, replay=replay)
        with self.assertRaisesRegex(RuntimeError, "lacks selective"):
            preview.review(raw, RUN, modified, "http://127.0.0.1:8000",
                           legacy, lambda: None, approval)
        approval.assert_not_called()

    def test_off_target_and_unknown_plan_never_execute(self):
        raw = encoded(plan.select(RUN))
        modified = email.utils.format_datetime(dt.datetime.now(dt.timezone.utc), usegmt=True)
        def replay(target, run_id, *, scenario_ids, fixture_ids):
            raise AssertionError("must not execute")
        runner = types.SimpleNamespace(SCENARIOS=grinchbot.SCENARIOS,
                                       validate_target=grinchbot.validate_target, replay=replay)
        approval = mock.Mock(return_value="approve " + RUN)
        for data, target in ((raw, "http://example.com:8000"),
                             (encoded({**plan.select(RUN), "scenario_ids": ["unknown"]}), "http://127.0.0.1:8000"),
                             (raw, "http://127.0.0.1:8000/path")):
            with self.subTest(target=target), self.assertRaises(ValueError):
                preview.review(data, RUN, modified, target, runner, lambda: None, approval)
        approval.assert_not_called()
        permissive = types.SimpleNamespace(SCENARIOS=grinchbot.SCENARIOS,
                                           validate_target=lambda target: target, replay=replay)
        with self.assertRaises(ValueError):
            preview.review(raw, RUN, modified, "http://example.com:8000", permissive,
                           lambda: None, approval)

    def test_bridge_fetches_once_and_passes_only_approved_ids(self):
        raw = encoded(plan.select(RUN))
        modified = email.utils.format_datetime(dt.datetime.now(dt.timezone.utc), usegmt=True)
        calls = []

        def replay(target, run_id, *, scenario_ids, fixture_ids):
            calls.append((target, run_id, scenario_ids, fixture_ids))

        runner = types.SimpleNamespace(SCENARIOS=grinchbot.SCENARIOS,
                                       validate_target=grinchbot.validate_target, replay=replay)
        sub, tenant, principal = (str(uuid.uuid4()) for _ in range(3))
        args = ["preview.py", "--subscription", sub, "--tenant", tenant, "--principal", principal,
                "--storage-account", "examplestorage", "--run-id", RUN]
        with mock.patch.object(tools, "grinchbot", runner), mock.patch.object(sys, "argv", args), \
                mock.patch.object(preview, "preflight", return_value=(sub, tenant, principal)) as check, \
                mock.patch.object(preview, "token", return_value="azure-token"), \
                mock.patch.object(preview, "fetch", return_value=(raw, modified)) as fetch, \
                mock.patch("builtins.input", return_value="approve " + RUN), \
                mock.patch("sys.stdout", new_callable=io.StringIO):
            preview.main()
        fetch.assert_called_once_with("examplestorage", RUN, "azure-token")
        self.assertEqual(check.call_count, 3)
        selected = plan.select(RUN)
        self.assertEqual(calls, [("http://127.0.0.1:8000", RUN, tuple(selected["scenario_ids"]),
                                 tuple(selected["fixture_ids"]))])

    def test_identity_change_after_approval_blocks_execution(self):
        raw = encoded(plan.select(RUN))
        modified = email.utils.format_datetime(dt.datetime.now(dt.timezone.utc), usegmt=True)
        def replay(target, run_id, *, scenario_ids, fixture_ids):
            raise AssertionError("must not execute")
        runner = types.SimpleNamespace(SCENARIOS=grinchbot.SCENARIOS,
                                       validate_target=grinchbot.validate_target, replay=replay)
        with mock.patch("sys.stdout", new_callable=io.StringIO), self.assertRaisesRegex(ValueError, "identity"):
            preview.review(raw, RUN, modified, "http://127.0.0.1:8000", runner,
                           mock.Mock(side_effect=ValueError("identity changed")), lambda _: "approve " + RUN)

    def test_freshness(self):
        now = dt.datetime(2026, 12, 3, 10, 0, tzinfo=dt.timezone.utc)
        make_header = lambda seconds: email.utils.format_datetime(now - dt.timedelta(seconds=seconds), usegmt=True)
        preview.validate_freshness(make_header(600), now)
        for header in (None, "bad", make_header(601), make_header(-61)):
            with self.subTest(header=header), self.assertRaises(ValueError):
                preview.validate_freshness(header, now)

    def test_fetch_bounds_data_and_uses_fixed_blob_target(self):
        response = mock.MagicMock()
        response.__enter__.return_value = response
        response.headers = {"Last-Modified": email.utils.format_datetime(dt.datetime.now(dt.timezone.utc), usegmt=True)}
        response.read.return_value = b"x" * (plan.MAX_BYTES + 1)
        with mock.patch.object(preview, "open_no_redirect", return_value=response) as opening:
            raw, _ = preview.fetch("examplestorage", RUN, "token")
            self.assertEqual(len(raw), plan.MAX_BYTES + 1)
            self.assertEqual(response.read.call_args.args[0], plan.MAX_BYTES + 1)
            self.assertEqual(opening.call_args.args[0].full_url,
                             f"https://examplestorage.blob.core.windows.net/plans/{RUN}.json")
            with self.assertRaises(ValueError):
                plan.validate(raw, RUN)
        with self.assertRaises(ValueError):
            preview.fetch("evil.example", RUN, "token")

    def test_job_uses_managed_identity_and_create_only_upload(self):
        blob = mock.Mock()
        stored = encoded(plan.select(RUN))
        blob.get_blob_properties.return_value = types.SimpleNamespace(
            size=len(stored), last_modified=dt.datetime.now(dt.timezone.utc))

        def download_blob(*, offset=None, length=None, timeout=None):
            if offset is None and length is not None:
                raise ValueError("An offset is required for a bounded download")
            self.assertEqual((offset, length, timeout), (0, plan.MAX_BYTES + 1, 30))
            return types.SimpleNamespace(readall=lambda: stored)

        blob.download_blob.side_effect = download_blob
        service = mock.Mock()
        service.get_blob_client.return_value = blob
        credential = mock.Mock()
        identity_module = mock.Mock(ManagedIdentityCredential=credential)
        storage_module = mock.Mock(BlobServiceClient=mock.Mock(return_value=service))
        with mock.patch.dict(sys.modules, {"azure": mock.Mock(), "azure.identity": identity_module,
                                         "azure.storage": mock.Mock(), "azure.storage.blob": storage_module}), \
                mock.patch.dict("os.environ", {"STORAGE_ACCOUNT": "examplestorage",
                                              "RUN_ID": RUN, "AZURE_CLIENT_ID": "client"}), \
                mock.patch("sys.stdout", new_callable=io.StringIO) as output:
            job.main()
        credential.assert_called_once_with(client_id="client")
        credential.return_value.get_token.assert_called_once_with("https://storage.azure.com/.default")
        service.get_blob_client.assert_called_once_with(container="plans", blob=f"{RUN}.json")
        self.assertFalse(blob.upload_blob.call_args.kwargs["overwrite"])
        self.assertEqual(plan.validate(blob.upload_blob.call_args.args[0], RUN), plan.select(RUN))
        self.assertIn("Planner stage=private_blob_readback", output.getvalue())
        lines = [json.dumps({"Log": line}) for line in output.getvalue().splitlines()]
        raw, _ = preview.parse_relay("\n".join(lines), "examplestorage", RUN)
        self.assertEqual(raw, stored)

    def test_job_failure_summary_uses_only_sanitized_error_metadata(self):
        error = RuntimeError("secret request contents")
        error.response = mock.Mock(status_code=403, headers={"x-ms-error-code": "AuthorizationPermissionMismatch"})
        self.assertIn("status=403 code=AuthorizationPermissionMismatch", job.failure_summary(error))
        error.response.headers["x-ms-error-code"] = "secret request contents"
        self.assertEqual(job.failure_summary(error), "RuntimeError status=403 code=")
        error.response = types.SimpleNamespace(status_code=503)
        self.assertEqual(job.failure_summary(error), "RuntimeError status=503 code=")

    def test_job_rejects_changed_blob_before_logging_a_plan(self):
        blob = mock.Mock()
        stored = b" " + encoded(plan.select(RUN))
        blob.get_blob_properties.return_value = types.SimpleNamespace(
            size=len(stored), last_modified=dt.datetime.now(dt.timezone.utc))
        blob.download_blob.return_value.readall.return_value = stored
        service = mock.Mock()
        service.get_blob_client.return_value = blob
        modules = {"azure": mock.Mock(), "azure.identity": mock.Mock(),
                   "azure.storage": mock.Mock(),
                   "azure.storage.blob": mock.Mock(BlobServiceClient=mock.Mock(return_value=service))}
        with mock.patch.dict(sys.modules, modules), \
                mock.patch.dict("os.environ", {"STORAGE_ACCOUNT": "examplestorage",
                                              "RUN_ID": RUN, "AZURE_CLIENT_ID": "client"}), \
                mock.patch("sys.stdout", new_callable=io.StringIO) as output:
            with self.assertRaisesRegex(ValueError, "changed after creation"):
                job.main()
        self.assertNotIn("HQ_PLAN_V1", output.getvalue())

    def test_job_rejects_invalid_blob_metadata_before_readback(self):
        blob = mock.Mock()
        service = mock.Mock()
        service.get_blob_client.return_value = blob
        modules = {"azure": mock.Mock(), "azure.identity": mock.Mock(),
                   "azure.storage": mock.Mock(),
                   "azure.storage.blob": mock.Mock(BlobServiceClient=mock.Mock(return_value=service))}
        for size, modified in ((None, dt.datetime.now(dt.timezone.utc)),
                               (plan.MAX_BYTES + 1, dt.datetime.now(dt.timezone.utc)),
                               (1, dt.datetime.now())):
            blob.get_blob_properties.return_value = types.SimpleNamespace(size=size, last_modified=modified)
            with self.subTest(size=size, modified=modified), mock.patch.dict(sys.modules, modules), \
                    mock.patch.dict("os.environ", {"STORAGE_ACCOUNT": "examplestorage",
                                                  "RUN_ID": RUN, "AZURE_CLIENT_ID": "client"}), \
                    mock.patch("sys.stdout", new_callable=io.StringIO), self.assertRaises(ValueError):
                job.main()
        blob.download_blob.assert_not_called()


class IdentityTests(unittest.TestCase):
    def test_cli_failure_identifies_command_without_exposing_output(self):
        result = types.SimpleNamespace(returncode=1, stdout="", stderr="sensitive request output")
        with mock.patch.object(azure_common.shutil, "which", return_value="az"), \
                mock.patch.object(azure_common.subprocess, "run", return_value=result), \
                self.assertRaises(RuntimeError) as error:
            azure_common.az("containerapp", "job", "replica", "list", "--subscription", "secret-value")
        self.assertIn("containerapp job replica failed (exit 1)", str(error.exception))
        self.assertNotIn("sensitive", str(error.exception))
        self.assertNotIn("secret-value", str(error.exception))

    def test_preflight_checks_selected_user_and_target(self):
        subscription, tenant, principal = (str(uuid.uuid4()) for _ in range(3))
        account = {"id": subscription, "tenantId": tenant, "user": {"type": "user"}}
        with mock.patch.object(azure_common, "az", side_effect=[{"name": "AzureCloud"}, account, {"id": principal}]):
            self.assertEqual(azure_common.preflight(subscription, tenant, principal), (subscription, tenant, principal))
        account["user"]["type"] = "servicePrincipal"
        with mock.patch.object(azure_common, "az", side_effect=[{"name": "AzureCloud"}, account]):
            with self.assertRaises(ValueError):
                azure_common.preflight(subscription, tenant, principal)

    def test_token_identity_switch_rejected(self):
        principal, tenant = str(uuid.uuid4()), str(uuid.uuid4())
        payload = base64.urlsafe_b64encode(json.dumps({"oid": principal, "tid": tenant}).encode()).decode().rstrip("=")
        with mock.patch.object(azure_common, "az", return_value={"accessToken": f"x.{payload}.y"}):
            self.assertEqual(azure_common.token("resource", "sub", tenant, principal), f"x.{payload}.y")
            with self.assertRaises(ValueError):
                azure_common.token("resource", "sub", tenant, str(uuid.uuid4()))

    def test_redirects_are_not_followed(self):
        handler = azure_common.NoRedirect()
        self.assertIsNone(handler.redirect_request(mock.Mock(), None, 302, "redirect", {}, "https://evil.example"))


class SocTests(unittest.TestCase):
    def test_preview_never_contacts_azure(self):
        args = ["soc.py", "--db", "workshop.sqlite3", "--run-id", "baseline-1", "--preview"]
        with mock.patch.object(sys, "argv", args), \
                mock.patch.object(soc, "load_events", return_value=[{"Result": "success"}]), \
                mock.patch.object(soc, "preflight") as identity, mock.patch.object(soc, "request") as request, \
                mock.patch("sys.stdout", new_callable=io.StringIO) as output:
            soc.main()
        identity.assert_not_called()
        request.assert_not_called()
        self.assertIn("nothing uploaded", output.getvalue())

    def test_query_existing_batch_never_reuploads_and_detects_duplicates(self):
        sub, tenant, principal, workspace = (str(uuid.uuid4()) for _ in range(4))
        args = ["soc.py", "--subscription", sub, "--tenant", tenant, "--principal", principal,
                "--resource-group", "test-rg", "--dcr", "test-dcr", "--workspace-id", workspace,
                "--db", "workshop.sqlite3", "--run-id", "baseline-1", "--query-batch", RUN]
        for row, error in (([1, 1], None), ([2, 2], "duplicate"), ([1, 0], "RunId")):
            with self.subTest(row=row), mock.patch.object(sys, "argv", args), \
                    mock.patch.object(soc, "load_events", return_value=[{"Result": "success"}]), \
                    mock.patch.object(soc, "preflight", return_value=(sub, tenant, principal)), \
                    mock.patch.object(soc, "az") as azure, mock.patch.object(soc, "token", return_value="token"), \
                    mock.patch.object(soc, "request", return_value=json.dumps({"tables": [{"rows": [row]}]}).encode()) as request, \
                    mock.patch("sys.stdout", new_callable=io.StringIO):
                if error is None:
                    soc.main()
                else:
                    with self.assertRaisesRegex(ValueError, error):
                        soc.main()
            azure.assert_not_called()
            request.assert_called_once()
            self.assertIn("api.loganalytics.azure.com", request.call_args.args[0])
            self.assertIn(RUN, request.call_args.args[2]["query"])
            self.assertIn("baseline-1", request.call_args.args[2]["query"])

    def test_loads_actual_workshop_rows_and_excludes_details(self):
        with tempfile.TemporaryDirectory() as directory:
            path = pathlib.Path(directory) / "workshop.sqlite3"
            with mock.patch.object(store, "DB_PATH", path):
                store.initialize()
                telemetry.record("baseline-1", "holly", "web", "read_gift", "gift-2", "success",
                                 address="private address", credential="secret")
                telemetry.record("other", "ivy", "web", "read_gift", "gift-1", "success")
            rows = soc.load_events(path, "baseline-1", RUN)
            gc.collect()  # The core's SQLite context managers do not close connections.
        self.assertEqual(len(rows), 1)
        self.assertEqual({key: rows[0][key] for key in ("BatchId", "RunId", "Actor", "Surface", "Action", "Target", "Result")},
                         {"BatchId": RUN, "RunId": "baseline-1", "Actor": "holly", "Surface": "web",
                          "Action": "read_gift", "Target": "gift-2", "Result": "success"})
        self.assertNotIn("private address", json.dumps(rows))
        self.assertNotIn("secret", json.dumps(rows))
        self.assertIsNotNone(dt.datetime.fromisoformat(rows[0]["TimeGenerated"]).tzinfo)

    def test_rejects_bad_rows_missing_and_over_limit(self):
        with tempfile.TemporaryDirectory() as directory:
            path = pathlib.Path(directory) / "workshop.sqlite3"
            with mock.patch.object(store, "DB_PATH", path):
                store.initialize()
                telemetry.record("bad", "holly", "web", "read_gift", "private@example.com", "success")
                for _ in range(101):
                    telemetry.record("too-many", "holly", "web", "read_gift", "gift-2", "success")
            for run in ("bad", "too-many", "missing", 'bad"or 1=1'):
                with self.subTest(run=run), self.assertRaises(ValueError):
                    soc.load_events(path, run, RUN)
            absent = pathlib.Path(directory) / "absent.sqlite3"
            with self.assertRaises(FileNotFoundError):
                soc.load_events(absent, "valid", RUN)
            self.assertFalse(absent.exists())
            gc.collect()

    def test_rejects_each_non_catalog_or_invalid_field(self):
        fields = {
            "actor": "person@example.com",
            "surface": "unknown",
            "action": "custom command",
            "target": "gift-3",
            "result": "other",
            "timestamp": "not-a-date",
        }
        with tempfile.TemporaryDirectory() as directory:
            path = pathlib.Path(directory) / "workshop.sqlite3"
            with mock.patch.object(store, "DB_PATH", path):
                store.initialize()
                for field in fields:
                    telemetry.record(field, "holly", "web", "read_gift", "gift-2", "success")
            with closing(sqlite3.connect(path)) as db:
                for field, value in fields.items():
                    # Field names are fixed test constants, never external input.
                    db.execute(f"UPDATE events SET {field} = ? WHERE run_id = ?", (value, field))
                db.commit()
            for field in fields:
                with self.subTest(field=field), self.assertRaises(ValueError):
                    soc.load_events(path, field, RUN)
            gc.collect()

    def test_upload_uses_selected_database_rows(self):
        sub, tenant, principal, workspace = (str(uuid.uuid4()) for _ in range(4))
        dcr = {"properties": {"endpoints": {"logsIngestion": "https://x.ingest.monitor.azure.com"},
                              "immutableId": "dcr-" + "a" * 32}}
        sent = []

        def fake_request(url, access_token, payload):
            sent.append((url, payload))
            return b'{"tables":[{"rows":[[1]]}]}' if "loganalytics" in url else b""

        with tempfile.TemporaryDirectory() as directory:
            path = pathlib.Path(directory) / "workshop.sqlite3"
            with mock.patch.object(store, "DB_PATH", path):
                store.initialize()
                telemetry.record("baseline-1", "holly", "web", "change_address", "gift-2", "success",
                                 address="do not export")
            args = ["soc.py", "--subscription", sub, "--tenant", tenant, "--principal", principal,
                    "--resource-group", "test-rg", "--dcr", "test-dcr", "--workspace-id", workspace,
                    "--db", str(path), "--run-id", "baseline-1"]
            with mock.patch.object(sys, "argv", args), mock.patch.object(soc, "preflight", return_value=(sub, tenant, principal)), \
                    mock.patch.object(soc, "az", return_value=dcr), mock.patch.object(soc, "token", return_value="token"), \
                    mock.patch.object(soc, "request", side_effect=fake_request), mock.patch("sys.stdout", new_callable=io.StringIO):
                soc.main()
            gc.collect()
        self.assertEqual(len(sent), 2)
        row = sent[0][1][0]
        self.assertEqual((row["RunId"], row["Actor"], row["Action"], row["Target"], row["Result"]),
                         ("baseline-1", "holly", "change_address", "gift-2", "success"))
        self.assertNotIn("do not export", json.dumps(sent))
        self.assertIn(row["BatchId"], sent[1][1]["query"])

    def test_polls_real_query_and_stops_at_deadline(self):
        sub, tenant, principal, workspace = (str(uuid.uuid4()) for _ in range(4))
        args = ["soc.py", "--subscription", sub, "--tenant", tenant, "--principal", principal,
                "--resource-group", "test-rg", "--dcr", "test-dcr", "--workspace-id", workspace,
                "--db", "workshop.sqlite3", "--run-id", "baseline-1", "--timeout", "30"]
        dcr = {"properties": {"endpoints": {"logsIngestion": "https://x.ingest.monitor.azure.com"},
                              "immutableId": "dcr-" + "a" * 32}}
        sent = []

        def fake_request(url, access_token, payload):
            sent.append((url, payload))
            return b'{"tables":[{"rows":[[0]]}]}' if "loganalytics" in url else b""

        with mock.patch.object(sys, "argv", args), mock.patch.object(soc, "load_events", return_value=[{"Result": "success"}]), \
                mock.patch.object(soc, "preflight", return_value=(sub, tenant, principal)), \
                mock.patch.object(soc, "az", return_value=dcr), mock.patch.object(soc, "token", return_value="token"), \
                mock.patch.object(soc, "request", side_effect=fake_request), \
                mock.patch.object(soc.time, "monotonic", side_effect=[0, 0, 0, 31]), \
                mock.patch.object(soc.time, "sleep"), mock.patch("sys.stdout", new_callable=io.StringIO):
            with self.assertRaises(TimeoutError):
                soc.main()
        self.assertEqual(len(sent), 2)
        self.assertIn("SantaWorkshop_CL | where BatchId", sent[1][1]["query"])

    def test_refuses_untrusted_ingestion_endpoint(self):
        sub, tenant, principal, workspace = (str(uuid.uuid4()) for _ in range(4))
        args = ["soc.py", "--subscription", sub, "--tenant", tenant, "--principal", principal,
                "--resource-group", "test-rg", "--dcr", "test-dcr", "--workspace-id", workspace,
                "--db", "workshop.sqlite3", "--run-id", "baseline-1"]
        dcr = {"properties": {"endpoints": {"logsIngestion": "https://evil.example"}}}
        with mock.patch.object(sys, "argv", args), mock.patch.object(soc, "load_events", return_value=[{"Result": "success"}]), \
                mock.patch.object(soc, "preflight", return_value=(sub, tenant, principal)), \
                mock.patch.object(soc, "az", return_value=dcr), mock.patch.object(soc, "request") as request:
            with self.assertRaises(ValueError):
                soc.main()
            request.assert_not_called()


@unittest.skipUnless(shutil.which("bicep"), "Bicep CLI not installed")
class InfrastructureTests(unittest.TestCase):
    def template(self, path):
        return json.loads(subprocess.check_output(
            [shutil.which("bicep"), "build", str(ROOT / path), "--stdout"], timeout=60))

    def test_soc_direct_dcr_and_narrow_role(self):
        template = self.template("soc/main.bicep")
        resources = template["resources"]
        self.assertEqual([col["name"] for col in template["variables"]["columns"]],
                         ["TimeGenerated", "BatchId", "RunId", "Actor", "Surface", "Action", "Target", "Result"])
        dcr = next(item for item in resources if item["type"] == "Microsoft.Insights/dataCollectionRules")
        role = next(item for item in resources if item["type"] == "Microsoft.Authorization/roleAssignments")
        self.assertEqual(dcr["kind"], "Direct")
        self.assertIn("dataCollectionRules", role["scope"])
        self.assertIn("3913510d-42f4-4e42-8a64-420c390055eb", role["properties"]["roleDefinitionId"])

    def test_hq_job_and_scoped_roles(self):
        resources = self.template("hq/main.bicep")["resources"]
        job_resource = next(item for item in resources if item["type"] == "Microsoft.App/jobs")
        storage = next(item for item in resources if item["type"] == "Microsoft.Storage/storageAccounts")
        registry = next(item for item in resources if item["type"] == "Microsoft.ContainerRegistry/registries")
        environment = next(item for item in resources if item["type"] == "Microsoft.App/managedEnvironments")
        config = job_resource["properties"]["configuration"]
        self.assertEqual(job_resource["condition"], "[parameters('deployJob')]")
        self.assertEqual(config["triggerType"], "Manual")
        self.assertEqual(config["replicaTimeout"], 180)
        self.assertEqual(config["replicaRetryLimit"], 0)
        self.assertEqual(config["manualTriggerConfig"], {"parallelism": 1, "replicaCompletionCount": 1})
        self.assertNotIn("ingress", config)
        self.assertNotIn("secrets", config)
        self.assertFalse(storage["properties"]["allowSharedKeyAccess"])
        self.assertFalse(storage["properties"]["allowBlobPublicAccess"])
        self.assertFalse(registry["properties"]["adminUserEnabled"])
        self.assertNotIn("appLogsConfiguration", environment["properties"])
        roles = [item for item in resources if item["type"] == "Microsoft.Authorization/roleAssignments"]
        self.assertEqual(len(roles), 2)
        self.assertTrue(any("blobServices/containers" in role["scope"] for role in roles))
        self.assertTrue(any("ContainerRegistry/registries" in role["scope"] for role in roles))


if __name__ == "__main__":
    unittest.main()
