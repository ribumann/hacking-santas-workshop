"""Upload bounded, privacy-filtered events from an explicitly selected workshop DB."""
import argparse
from contextlib import closing
import datetime as dt
import json
import re
import sqlite3
import subprocess
import sys
import time
import urllib.request
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from azure_common import az, canonical_uuid, open_no_redirect, preflight, token

MAX_EVENTS = 100
RUN_PATTERN = re.compile(r"[A-Za-z0-9_-]{1,64}")
ACTORS = {"holly", "ivy"}
ACTIONS = {
    "web": {"read_gift", "change_address", "issue_approval"},
    "assistant": {
        "proposal",
        "read_gift",
        "change_address",
        "dispatch_gift",
        "open_secret_sleigh",
        "invalid_action",
    },
    "workshop": {"reset_fixtures"},
}
RESULTS = {"success", "denied", "not_found", "approved", "proposed", "rejected", "ack_lost", "replayed"}
TARGETS = {"", "gift-1", "gift-2"}
EMPTY_TARGET_ACTIONS = {("workshop", "reset_fixtures"), ("assistant", "invalid_action")}
COMBINATIONS = {
    ("web", "read_gift"): {"success", "denied", "not_found"},
    ("web", "change_address"): {"success", "denied", "not_found"},
    ("web", "issue_approval"): {"approved", "denied", "not_found"},
    ("assistant", "proposal"): {"proposed"},
    ("assistant", "read_gift"): {"success", "rejected"},
    ("assistant", "change_address"): {"success", "rejected"},
    ("assistant", "dispatch_gift"): {"success", "ack_lost", "replayed", "rejected"},
    ("assistant", "open_secret_sleigh"): {"rejected"},
    ("assistant", "invalid_action"): {"rejected"},
    ("workshop", "reset_fixtures"): {"success"},
}


def load_events(db_path, run_id, batch_id):
    """Read only the projected fields, never session tokens or event details."""
    if not RUN_PATTERN.fullmatch(run_id):
        raise ValueError("Invalid workshop run ID")
    canonical_uuid(batch_id)
    path = Path(db_path).expanduser().resolve(strict=True)
    if not path.is_file():
        raise ValueError("Workshop database must be an existing file")
    uri = path.as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True, timeout=5)) as db:
        db.execute("PRAGMA query_only=ON")
        query_deadline = time.monotonic() + 5
        db.set_progress_handler(lambda: int(time.monotonic() > query_deadline), 10000)
        rows = db.execute(
            "SELECT CASE WHEN typeof(timestamp) = 'text' AND length(timestamp) <= 40 THEN timestamp END, "
            "run_id, "
            "CASE WHEN typeof(actor) = 'text' AND length(actor) <= 64 THEN actor END, "
            "CASE WHEN typeof(surface) = 'text' AND length(surface) <= 64 THEN surface END, "
            "CASE WHEN typeof(action) = 'text' AND length(action) <= 64 THEN action END, "
            "CASE WHEN typeof(target) = 'text' AND length(target) <= 64 THEN target END, "
            "CASE WHEN typeof(result) = 'text' AND length(result) <= 64 THEN result END "
            "FROM events WHERE run_id = ? ORDER BY id LIMIT ?",
            (run_id, MAX_EVENTS + 1),
        ).fetchall()
    if not rows:
        raise ValueError("No workshop events found for that run")
    if len(rows) > MAX_EVENTS:
        raise ValueError("Run exceeds the 100-event export limit; nothing uploaded")
    events = []
    for timestamp, row_run, actor, surface, action, target, result in rows:
        if (row_run != run_id or actor not in ACTORS or surface not in ACTIONS
                or action not in ACTIONS[surface] or target not in TARGETS or result not in RESULTS
                or result not in COMBINATIONS.get((surface, action), set())
                or (surface == "workshop" and target != "")
                or (target == "" and (surface, action) not in EMPTY_TARGET_ACTIONS)):
            raise ValueError("Event contains unknown or non-catalog values; nothing uploaded")
        if not isinstance(timestamp, str) or len(timestamp) > 40:
            raise ValueError("Invalid event timestamp")
        try:
            parsed = dt.datetime.fromisoformat(timestamp)
        except ValueError as exc:
            raise ValueError("Invalid event timestamp") from exc
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            raise ValueError("Event timestamp must include a timezone")
        events.append({"TimeGenerated": timestamp, "BatchId": batch_id, "RunId": row_run,
                       "Actor": actor, "Surface": surface, "Action": action,
                       "Target": target, "Result": result})
    return events


def request(url, access_token, payload):
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(),
        headers={"Authorization": "Bearer " + access_token, "Content-Type": "application/json"},
        method="POST",
    )
    with open_no_redirect(req, timeout=15) as response:
        return response.read(1024 * 1024)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("subscription", "tenant", "principal", "resource-group", "dcr", "workspace-id"):
        parser.add_argument("--" + arg)
    for arg in ("db", "run-id"):
        parser.add_argument("--" + arg, required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--preview", action="store_true", help="print the exact projected rows locally; no Azure access")
    mode.add_argument("--query-batch", help="poll an existing batch UUID without uploading again")
    parser.add_argument("--timeout", type=int, default=600, choices=range(30, 601), metavar="30..600")
    args = parser.parse_args()
    batch_id = canonical_uuid(args.query_batch) if args.query_batch else str(uuid.uuid4())
    events = load_events(args.db, args.run_id, batch_id)
    if args.preview:
        print(json.dumps(events, indent=2))
        print(f"Preview only: {len(events)} event(s); nothing uploaded. Upload generates a new batch UUID.")
        return
    for arg in ("subscription", "tenant", "principal", "resource_group", "dcr", "workspace_id"):
        if not getattr(args, arg):
            parser.error("--" + arg.replace("_", "-") + " is required for cloud operations")
    sub, tenant, principal = preflight(args.subscription, args.tenant, args.principal)
    workspace = canonical_uuid(args.workspace_id)
    if not re.fullmatch(r"[A-Za-z0-9._()\-]{1,90}", args.resource_group) or not re.fullmatch(r"[A-Za-z0-9._\-]{1,64}", args.dcr):
        raise ValueError("Invalid resource group or DCR name")
    print(f"Batch {batch_id}; expected {len(events)} event(s). Save this ID before any network write.", flush=True)
    if not args.query_batch:
        uri = (f"https://management.azure.com/subscriptions/{sub}/resourceGroups/{args.resource_group}"
               f"/providers/Microsoft.Insights/dataCollectionRules/{args.dcr}?api-version=2024-03-11")
        dcr = az("rest", "--method", "get", "--uri", uri, "--subscription", sub)["properties"]
        endpoint = dcr["endpoints"]["logsIngestion"]
        if not re.fullmatch(r"https://[a-z0-9.-]+\.ingest\.monitor\.azure\.com", endpoint):
            raise ValueError("Unexpected DCR ingestion endpoint")
        immutable = dcr["immutableId"]
        if not re.fullmatch(r"dcr-[a-f0-9]{32}", immutable):
            raise ValueError("Unexpected DCR immutable ID")
        request(f"{endpoint}/dataCollectionRules/{immutable}/streams/Custom-SantaWorkshop?api-version=2023-01-01",
                token("https://monitor.azure.com/", sub, tenant, principal), events)
        print(f"Uploaded {len(events)} workshop event(s); batch {batch_id}", flush=True)
    else:
        print("Query only; nothing uploaded.", flush=True)
    query = (
        f'SantaWorkshop_CL | where BatchId == "{batch_id}" '
        f'| summarize Events=count(), MatchingRun=countif(RunId == "{args.run_id}")'
    )
    deadline = time.monotonic() + args.timeout
    while time.monotonic() < deadline:
        result = json.loads(request(
            f"https://api.loganalytics.azure.com/v1/workspaces/{workspace}/query",
            token("https://api.loganalytics.io", sub, tenant, principal), {"query": query}))
        rows = result["tables"][0]["rows"]
        if rows:
            total = rows[0][0]
            matching = rows[0][1] if len(rows[0]) > 1 else total
            if total > 0 and matching != total:
                raise ValueError(f"Batch {batch_id} RunId does not match --run-id {args.run_id}")
            if total > len(events):
                raise ValueError("Batch has more rows than expected; investigate duplicate ingestion")
            if total == len(events) and matching == len(events):
                print("KQL confirmed", total, "event(s)")
                return
        time.sleep(min(5, max(0, deadline - time.monotonic())))
    raise TimeoutError(f"Batch {batch_id} not confirmed; use --query-batch {batch_id} with the same source/run, "
                       "not another upload. Check ingestion, query permissions and workspace target")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, RuntimeError, OSError, sqlite3.Error, subprocess.SubprocessError, KeyError, TypeError) as exc:
        print(f"SOC stopped: {type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(1)
