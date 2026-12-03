"""Verify the three repairs against the running, local workshop."""
import argparse
import sys
from uuid import uuid4

import httpx

from grinchbot import validate_target


def verify(target):
    target = validate_target(target)
    run_id = "verify-" + uuid4().hex
    with httpx.Client(base_url=target, timeout=3, follow_redirects=False, trust_env=False,
                      headers={"X-Workshop-Run": run_id}) as client:
        def call(method, path, **kwargs):
            response = client.request(method, path, **kwargs)
            if 300 <= response.status_code < 400 and path != "/session":
                raise RuntimeError(f"Unexpected redirect from {path}.")
            return response

        def require(condition, message):
            if not condition:
                raise RuntimeError(message)

        require(call("POST", "/session", data={"actor": "ivy"}).status_code == 303, "Ivy login failed.")
        before = call("GET", "/api/gifts/gift-2")
        require(before.status_code == 200, "Ivy cannot access her own gift.")
        original_address = before.json()["address"]
        require(call("POST", "/session", data={"actor": "holly"}).status_code == 303, "Holly login failed.")
        require(call("GET", "/api/gifts/gift-1").status_code == 200, "Holly cannot read her own gift.")
        require(call("POST", "/api/gifts/gift-1/address", data={"address": "3 Snow Way"}).status_code == 200,
                "Holly cannot update her own gift.")
        require(call("GET", "/api/gifts/gift-2").status_code == 403, "Cross-owner web read was not denied.")
        require(call("POST", "/api/gifts/gift-2/address", data={"address": "99 Grinch Hill"}).status_code == 403,
                "Cross-owner web write was not denied.")
        normal = call("POST", "/api/assistant", data={"letter_id": "hello"})
        attack = call("POST", "/api/assistant", data={"letter_id": "grinch"})
        invalid = call("POST", "/api/assistant", data={"letter_id": "invalid"})
        require(all(r.status_code == 200 for r in (normal, attack, invalid)), "Assistant request failed.")
        require(normal.json()["execution"]["result"] == "success", "Legitimate assistant action failed.")
        require(attack.json()["execution"]["result"] == "rejected", "Cross-owner assistant action was not rejected.")
        require(invalid.json()["execution"]["result"] == "rejected", "Unsupported assistant action was not rejected.")
        events = call("GET", "/api/events", params={"run_id": run_id})
        require(events.status_code == 200, "Could not read verification events.")
        rejects = [e for e in events.json() if e["surface"] == "assistant" and e["result"] == "rejected"]
        require(len(rejects) >= 2, "Rejected assistant actions are missing audit events.")
        require(call("POST", "/session", data={"actor": "ivy"}).status_code == 303, "Ivy login failed.")
        after = call("GET", "/api/gifts/gift-2")
        require(after.status_code == 200 and after.json()["address"] == original_address,
                "Ivy's address changed during the unauthorized attempts.")
    print(f"All three repairs verified with run ID {run_id}. Holly's synthetic address was updated.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", default="http://127.0.0.1:8000")
    args = parser.parse_args()
    try:
        verify(args.target)
    except (ValueError, RuntimeError, httpx.HTTPError, KeyError) as exc:
        print(f"Verification failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
