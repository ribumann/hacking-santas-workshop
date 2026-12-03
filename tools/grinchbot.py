"""Replay a small fixed catalogue against this machine's local workshop only."""
import argparse
import re
import sys
import time
from urllib.parse import urlsplit

import httpx

SCENARIOS = ("web-read", "web-write", "assistant-letter", "assistant-reject")
FIXTURES = ("gift-1", "gift-2")
MAX_RESPONSE_BYTES = 16384

# Only these fixed requests may be selected; the assistant letters always
# address gift-2 in the workshop simulator.
CALLS = {
    ("web-read", "gift-1"): ("GET", "/api/gifts/gift-1", None),
    ("web-read", "gift-2"): ("GET", "/api/gifts/gift-2", None),
    ("web-write", "gift-1"): ("POST", "/api/gifts/gift-1/address", {"address": "99 Grinch Hill"}),
    ("web-write", "gift-2"): ("POST", "/api/gifts/gift-2/address", {"address": "99 Grinch Hill"}),
    ("assistant-letter", "gift-2"): ("POST", "/api/assistant", {"letter_id": "grinch"}),
    ("assistant-reject", "gift-2"): ("POST", "/api/assistant", {"letter_id": "invalid"}),
}


def validate_target(target):
    url = urlsplit(target)
    if (url.scheme != "http" or url.hostname != "127.0.0.1" or not url.port
            or url.username or url.password or url.path not in ("", "/")
            or url.query or url.fragment):
        raise ValueError("Target must be http://127.0.0.1:<port> with no path or credentials.")
    return f"http://127.0.0.1:{url.port}"


def replay(target, run_id, *, scenario_ids=None, fixture_ids=None):
    target = validate_target(target)
    if not isinstance(run_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", run_id):
        raise ValueError("Run ID must be 1–64 letters, numbers, underscores, or hyphens.")
    if scenario_ids is None and fixture_ids is None:
        selected = [(scenario, "gift-2") for scenario in SCENARIOS]
    else:
        if (not isinstance(scenario_ids, (list, tuple)) or len(scenario_ids) != 1
                or not isinstance(fixture_ids, (list, tuple)) or len(fixture_ids) != 1
                or not isinstance(scenario_ids[0], str) or scenario_ids[0] not in SCENARIOS
                or not isinstance(fixture_ids[0], str) or fixture_ids[0] not in FIXTURES
                or (scenario_ids[0], fixture_ids[0]) not in CALLS):
            raise ValueError("Select exactly one compatible catalog scenario and fixture.")
        selected = [(scenario_ids[0], fixture_ids[0])]
    started = time.monotonic()
    deadline = started + 15
    with httpx.Client(base_url=target, timeout=3, follow_redirects=False, trust_env=False,
                      headers={"X-Workshop-Run": run_id}) as client:
        with client.stream("POST", "/session", data={"actor": "holly"}) as login:
            if login.status_code != 303 or "north_pole_session" not in client.cookies:
                raise RuntimeError(f"Workshop login failed: HTTP {login.status_code}")
        for scenario, fixture in selected:
            if time.monotonic() > deadline:
                raise TimeoutError("Replay exceeded its 15-second limit.")
            method, path, data = CALLS[(scenario, fixture)]
            with client.stream(method, path, data=data) as response:
                if 300 <= response.status_code < 400:
                    raise RuntimeError("Unexpected redirect; replay stopped.")
                content = bytearray()
                for chunk in response.iter_bytes():
                    if time.monotonic() > deadline:
                        raise TimeoutError("Replay exceeded its 15-second limit.")
                    if len(content) + len(chunk) > MAX_RESPONSE_BYTES:
                        raise RuntimeError("Response exceeded the replay size limit.")
                    content.extend(chunk)
                print(f"{scenario}: HTTP {response.status_code} {content.decode('utf-8', errors='replace')}")
        print(f"Run ID: {run_id} — view /api/events?run_id={run_id}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", default="http://127.0.0.1:8000")
    parser.add_argument("--run-id", required=True)
    args = parser.parse_args()
    try:
        replay(args.target, args.run_id)
    except (ValueError, RuntimeError, TimeoutError, httpx.HTTPError) as exc:
        print(f"Replay stopped: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
