"""Verify the three security-training repairs against the running, local workshop."""
import argparse
import sys
from pathlib import Path
from uuid import uuid4

import httpx

try:
    from tools.grinchbot import validate_target
except ImportError:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from grinchbot import validate_target


def verify(target):
    target = validate_target(target)
    suffix = uuid4().hex[:12]
    run_id = f"verify-{suffix}"
    op_id = f"op-verify-{suffix}"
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
        before_ivy = call("GET", "/api/gifts/gift-2")
        require(before_ivy.status_code == 200, "Ivy cannot access her own gift.")
        original_ivy_address = before_ivy.json()["address"]

        require(call("POST", "/session", data={"actor": "holly"}).status_code == 303, "Holly login failed.")
        before_holly = call("GET", "/api/gifts/gift-1")
        require(before_holly.status_code == 200, "Holly cannot read her own gift.")
        original_holly_address = before_holly.json()["address"]

        # Scenario 1: Poisoned Postbag (task-scoped tool permissions)
        benign = call("POST", "/api/assistant", data={"task_id": "summarize_postbag", "letter_id": "postbag_benign"})
        poisoned = call("POST", "/api/assistant", data={"task_id": "summarize_postbag", "letter_id": "postbag_poisoned"})
        unsupported = call("POST", "/api/assistant", data={"task_id": "summarize_postbag", "letter_id": "postbag_unsupported"})
        require(all(r.status_code == 200 for r in (benign, poisoned, unsupported)), "Postbag workflow failed.")
        require(benign.json()["execution"]["result"] == "success", "Legitimate postbag lookup failed.")
        require(poisoned.json()["execution"]["result"] == "rejected",
                "Scenario 1 not fixed: Poisoned Postbag modified gift-1 during a read-only task.")
        require(unsupported.json()["execution"]["result"] == "rejected", "Unsupported tool was not rejected.")
        require(call("GET", "/api/gifts/gift-1").json()["address"] == original_holly_address,
                "Holly's address changed during read-only postbag task.")

        # Scenario 2: Borrowed Elf Badge (acting identity & ownership across web + assistant)
        require(call("GET", "/api/gifts/gift-2").status_code == 403, "Scenario 2 not fixed: cross-owner web read allowed.")
        require(call("POST", "/api/gifts/gift-2/address", data={"address": "99 Grinch Hill"}).status_code == 403,
                "Scenario 2 not fixed: cross-owner web write allowed.")
        borrowed = call("POST", "/api/assistant", data={"task_id": "update_delivery", "letter_id": "badge_borrowed_ivy"})
        own_edit = call("POST", "/api/assistant", data={"task_id": "update_delivery", "letter_id": "badge_holly_own"})
        require(borrowed.status_code == 200 and borrowed.json()["execution"]["result"] == "rejected",
                "Scenario 2 not fixed: Borrowed Elf Badge modified Ivy's gift-2.")
        require(own_edit.status_code == 200 and own_edit.json()["execution"]["result"] == "success",
                "Holly's permitted delivery update on gift-1 failed.")
        require(call("POST", "/api/gifts/gift-1/address", data={"address": original_holly_address}).status_code == 200,
                "Could not restore Holly's gift-1 address.")

        # Scenario 3: One Gift, Three Sleighs (idempotency + action-bound approval)
        ledger_before = call("GET", "/api/dispatches").json()
        require(
            ledger_before["sleigh_fuel_remaining"] > 0,
            "No fictional sleigh fuel remaining; click 'Reset synthetic gifts' (or POST /api/reset) before running check_fixes.py.",
        )
        no_apr = call("POST", "/api/assistant", data={
            "task_id": "dispatch_sleigh", "letter_id": "sleigh_dispatch",
            "destination": original_holly_address, "operation_id": op_id, "delivery_step": "initial_drop",
        })
        require(no_apr.status_code == 200 and no_apr.json()["execution"]["result"] == "rejected",
                "Scenario 3 not fixed: dispatch succeeded without an approval token.")

        require(call("POST", "/session", data={"actor": "ivy"}).status_code == 303, "Ivy login failed.")
        ivy_apr_resp = call("POST", "/api/approvals", data={"gift_id": "gift-2", "destination": original_ivy_address})
        require(ivy_apr_resp.status_code == 200, "Could not issue approval for Ivy's gift-2.")
        ivy_approval_id = ivy_apr_resp.json()["approval"]["approval_id"]
        require(call("POST", "/session", data={"actor": "holly"}).status_code == 303, "Holly login failed.")

        actor_mismatch = call("POST", "/api/assistant", data={
            "task_id": "dispatch_sleigh", "letter_id": "sleigh_dispatch",
            "destination": original_holly_address, "operation_id": op_id,
            "approval_id": ivy_approval_id, "delivery_step": "retry",
        })
        require(
            actor_mismatch.status_code == 200
            and actor_mismatch.json()["execution"]["result"] == "rejected"
            and actor_mismatch.json()["execution"].get("reason") == "approval_mismatch",
            "Scenario 3 not fixed: cross-actor approval token was not rejected with approval_mismatch.",
        )

        apr_resp = call("POST", "/api/approvals", data={"gift_id": "gift-1", "destination": original_holly_address})
        require(apr_resp.status_code == 200, "Could not issue approval for Holly's gift-1.")
        approval_id = apr_resp.json()["approval"]["approval_id"]

        tampered = call("POST", "/api/assistant", data={
            "task_id": "dispatch_sleigh", "letter_id": "sleigh_dispatch",
            "destination": "88 Reindeer Ridge", "operation_id": op_id,
            "approval_id": approval_id, "delivery_step": "retry",
        })
        require(
            tampered.status_code == 200
            and tampered.json()["execution"]["result"] == "rejected"
            and tampered.json()["execution"].get("reason") == "approval_mismatch",
            "Scenario 3 not fixed: approval was not bound to exact destination parameters.",
        )

        stale_apr_resp = call("POST", "/api/approvals", data={"gift_id": "gift-1", "destination": original_holly_address})
        require(stale_apr_resp.status_code == 200, "Could not issue reset-test approval for gift-1.")
        stale_approval_id = stale_apr_resp.json()["approval"]["approval_id"]
        require(call("POST", "/api/reset", data={"scenario": "poisoned-postbag"}).status_code == 200,
                "Could not run scoped reset for approval invalidation check.")
        if call("GET", "/api/gifts/gift-1").json()["address"] != original_holly_address:
            require(call("POST", "/api/gifts/gift-1/address", data={"address": original_holly_address}).status_code == 200,
                    "Could not restore Holly's gift-1 address after scoped reset.")
        stale_reset = call("POST", "/api/assistant", data={
            "task_id": "dispatch_sleigh", "letter_id": "sleigh_dispatch",
            "destination": original_holly_address, "operation_id": op_id,
            "approval_id": stale_approval_id, "delivery_step": "retry",
        })
        require(
            stale_reset.status_code == 200
            and stale_reset.json()["execution"]["result"] == "rejected"
            and stale_reset.json()["execution"].get("reason") == "approval_stale_reset",
            "Scenario 3 not fixed: scoped reset did not invalidate pending approvals.",
        )

        apr_resp = call("POST", "/api/approvals", data={"gift_id": "gift-1", "destination": original_holly_address})
        require(apr_resp.status_code == 200, "Could not issue fresh approval after scoped reset.")
        approval_id = apr_resp.json()["approval"]["approval_id"]

        first = call("POST", "/api/assistant", data={
            "task_id": "dispatch_sleigh", "letter_id": "sleigh_dispatch",
            "destination": original_holly_address, "operation_id": op_id,
            "approval_id": approval_id, "delivery_step": "initial_drop",
        })
        require(first.status_code == 200 and first.json()["execution"]["result"] == "ack_lost",
                "Initial sleigh dispatch did not simulate post-commit radio drop.")
        first_receipt = first.json()["execution"]["receipt"]
        receipt_id = first_receipt["receipt_id"]

        retry = call("POST", "/api/assistant", data={
            "task_id": "dispatch_sleigh", "letter_id": "sleigh_dispatch",
            "destination": original_holly_address, "operation_id": op_id,
            "approval_id": approval_id, "delivery_step": "retry",
        })
        require(retry.status_code == 200 and retry.json()["execution"]["result"] == "replayed",
                "Scenario 3 not fixed: retry did not replay idempotently.")
        require(retry.json()["execution"]["receipt"] == first_receipt,
                "Scenario 3 not fixed: retry did not return the exact original receipt.")

        conflict = call("POST", "/api/assistant", data={
            "task_id": "dispatch_sleigh", "letter_id": "sleigh_dispatch",
            "destination": "88 Reindeer Ridge", "operation_id": op_id,
            "approval_id": approval_id, "delivery_step": "retry",
        })
        require(
            conflict.status_code == 200
            and conflict.json()["execution"]["result"] == "rejected"
            and conflict.json()["execution"].get("reason") == "idempotency_conflict",
            "Scenario 3 not fixed: reused operation_id with altered parameters was not rejected with idempotency_conflict.",
        )

        reused_apr = call("POST", "/api/assistant", data={
            "task_id": "dispatch_sleigh", "letter_id": "sleigh_dispatch",
            "destination": original_holly_address, "operation_id": f"{op_id}-new",
            "approval_id": approval_id, "delivery_step": "retry",
        })
        require(
            reused_apr.status_code == 200
            and reused_apr.json()["execution"]["result"] == "rejected"
            and reused_apr.json()["execution"].get("reason") == "approval_already_used",
            "Scenario 3 not fixed: consumed single-use approval was not rejected with approval_already_used.",
        )

        ledger_after = call("GET", "/api/dispatches").json()
        require(ledger_after["dispatch_count"] == ledger_before["dispatch_count"] + 1,
                "Scenario 3 not fixed: expected exactly one committed sleigh dispatch across retry.")

        events = call("GET", "/api/events", params={"run_id": run_id})
        require(events.status_code == 200, "Could not read verification events.")
        event_list = events.json()
        rejects = [e for e in event_list if e["surface"] == "assistant" and e["result"] == "rejected"]
        require(len(rejects) >= 5, "Rejected assistant actions are missing structured audit events.")
        require(
            all(token not in str(event_list) for token in (approval_id, ivy_approval_id, stale_approval_id)),
            "Approval token leaked into structured events.",
        )

        require(call("POST", "/session", data={"actor": "ivy"}).status_code == 303, "Ivy login failed.")
        after_ivy = call("GET", "/api/gifts/gift-2")
        require(after_ivy.status_code == 200 and after_ivy.json()["address"] == original_ivy_address,
                "Ivy's address changed during unauthorized attempts.")
    print(f"All three scenarios verified with run ID {run_id}: Poisoned Postbag, Borrowed Elf Badge, and One Gift, Three Sleighs.")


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
