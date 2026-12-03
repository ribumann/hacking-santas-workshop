"""Fetch, review and execute a fresh plan only through a selective local runner."""
import argparse
import datetime as dt
import email.utils
import hashlib
import inspect
import json
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from azure_common import open_no_redirect, preflight, token
from plan import MAX_BYTES, run_id, validate

MAX_AGE_SECONDS = 600


def validate_freshness(header, now):
    if not header:
        raise ValueError("Missing blob Last-Modified header")
    try:
        modified = email.utils.parsedate_to_datetime(header)
        if modified.tzinfo is None:
            raise ValueError("Missing timezone")
        age = (now - modified).total_seconds()
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("Invalid blob Last-Modified header") from exc
    if age < -60 or age > MAX_AGE_SECONDS:
        raise ValueError("Plan blob is stale or has a future timestamp")


def fetch(account, run, access_token):
    if not re.fullmatch(r"[a-z0-9]{3,24}", account):
        raise ValueError("Invalid storage account")
    run_id(run)
    req = urllib.request.Request(
        f"https://{account}.blob.core.windows.net/plans/{run}.json",
        headers={"Authorization": "Bearer " + access_token,
                 "x-ms-version": "2023-11-03",
                 "x-ms-date": email.utils.format_datetime(dt.datetime.now(dt.timezone.utc), usegmt=True)},
    )
    with open_no_redirect(req) as response:
        modified = response.headers.get("Last-Modified")
        validate_freshness(modified, dt.datetime.now(dt.timezone.utc))
        raw = response.read(MAX_BYTES + 1)
    return raw, modified


def check_runner(runner, target, scenarios):
    if not isinstance(target, str):
        raise ValueError("Target must be a fixed loopback HTTP address")
    match = re.fullmatch(r"http://127\.0\.0\.1:([1-9][0-9]{0,4})/?", target)
    if not match or int(match.group(1)) > 65535:
        raise ValueError("Target must be http://127.0.0.1:<port> with no path or credentials")
    target = f"http://127.0.0.1:{match.group(1)}"
    if runner.validate_target(target) != target:
        raise ValueError("Core runner changed the loopback target")
    if not set(scenarios).issubset(set(runner.SCENARIOS)):
        raise ValueError("Plan scenarios are not in the local runner catalog")
    signature = inspect.signature(runner.replay)
    if not {"scenario_ids", "fixture_ids"}.issubset(signature.parameters):
        raise RuntimeError("Core GrinchBot lacks selective scenario_ids and fixture_ids support; no execution")
    try:
        signature.bind(target, "run", scenario_ids=(), fixture_ids=())
    except TypeError as exc:
        raise RuntimeError("Core GrinchBot selective runner interface is incompatible") from exc
    return target


def review(raw, run, modified, target, runner, identity_check, input_fn=None):
    validate_freshness(modified, dt.datetime.now(dt.timezone.utc))
    selected = validate(raw, run)
    scenario_ids = tuple(selected["scenario_ids"])
    fixture_ids = tuple(selected["fixture_ids"])
    target = check_runner(runner, target, scenario_ids)
    print(json.dumps(selected, indent=2))
    print("Local target:", target)
    print("SHA-256:", hashlib.sha256(raw).hexdigest())
    input_fn = input if input_fn is None else input_fn
    answer = input_fn(f"Type 'approve {run}' after reviewing, or anything else to reject: ")
    if answer != f"approve {run}":
        raise ValueError("Human did not approve the displayed plan")
    validate_freshness(modified, dt.datetime.now(dt.timezone.utc))
    identity_check()
    validate_freshness(modified, dt.datetime.now(dt.timezone.utc))
    runner.replay(target, run, scenario_ids=scenario_ids, fixture_ids=fixture_ids)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("subscription", "tenant", "principal", "storage-account", "run-id"):
        parser.add_argument("--" + arg, required=True)
    parser.add_argument("--target", default="http://127.0.0.1:8000")
    args = parser.parse_args()
    from tools import grinchbot
    # Fail before fetching any plan if this checkout cannot honor it.
    target = check_runner(grinchbot, args.target, ())
    sub, tenant, principal = preflight(args.subscription, args.tenant, args.principal)
    run_id(args.run_id)
    raw, modified = fetch(args.storage_account, args.run_id,
                          token("https://storage.azure.com/", sub, tenant, principal))
    preflight(sub, tenant, principal)
    review(raw, args.run_id, modified, target, grinchbot,
           lambda: preflight(sub, tenant, principal))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, RuntimeError, OSError, subprocess.SubprocessError, KeyError, TypeError, EOFError) as exc:
        print(f"Preview stopped: {type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(1)
