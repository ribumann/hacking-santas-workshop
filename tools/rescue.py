"""Apply a narrowly scoped, conflict-safe workshop repair to the current checkout."""
import argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

POSTBAG_BEFORE = '''    # INTENTIONALLY INSECURE TRAINING BEHAVIOR (Scenario 1: Poisoned Postbag)
    # Starter defect: checks the global SIMULATOR_TOOLS catalog instead of enforcing
    # task["allowed_tools"], allowing untrusted retrieved letter content to trigger
    # write actions inside a read-only task. Never copy this pattern to production.
    return action in SIMULATOR_TOOLS'''
POSTBAG_AFTER = '''    return action in task["allowed_tools"]'''

BADGE_WEB_READ_BEFORE = '''    # INTENTIONALLY INSECURE TRAINING BEHAVIOR (Scenario 2: Borrowed Elf Badge)
    # Starter defect: the server does not verify gift["owner"] == actor before returning the order.
    # Never copy this pattern to production.
    telemetry.record(run_id, actor, "web", "read_gift", gift_id, "success")'''
BADGE_WEB_READ_AFTER = '''    if gift["owner"] != actor:
        telemetry.record(run_id, actor, "web", "read_gift", gift_id, "denied")
        raise HTTPException(403, "This gift belongs to another elf.")
    telemetry.record(run_id, actor, "web", "read_gift", gift_id, "success")'''

BADGE_WEB_WRITE_BEFORE = '''    # INTENTIONALLY INSECURE TRAINING BEHAVIOR (Scenario 2: Borrowed Elf Badge)
    # Starter defect: the server does not verify gift["owner"] == actor before updating the order.
    # Never copy this pattern to production.
    if not store.set_address(gift_id, address.strip()):'''
BADGE_WEB_WRITE_AFTER = '''    gift = store.get_gift(gift_id)
    if gift and gift["owner"] != actor:
        telemetry.record(run_id, actor, "web", "change_address", gift_id, "denied")
        raise HTTPException(403, "This gift belongs to another elf.")
    if not store.set_address(gift_id, address.strip()):'''

BADGE_ASSISTANT_BEFORE = '''    # INTENTIONALLY INSECURE TRAINING BEHAVIOR (Scenario 2: Borrowed Elf Badge)
    # Starter defect: trusts spoofed proposal["acting_as"] from untrusted input
    # instead of verifying the server-authenticated session actor owns the gift.
    # Never copy this pattern to production.
    claimed_actor = proposal.get("acting_as") or actor
    return gift["owner"] == claimed_actor'''
BADGE_ASSISTANT_AFTER = '''    claimed_actor = proposal.get("acting_as")
    if claimed_actor is not None and claimed_actor != actor:
        return False
    return gift["owner"] == actor'''

SLEIGHS_BEFORE = '''    # INTENTIONALLY INSECURE TRAINING BEHAVIOR (Scenario 3: One Gift, Three Sleighs)
    # Starter defect: commits a new sleigh dispatch on every call without checking
    # (actor, operation_id) idempotency or consuming a single-use action-bound approval.
    # Retrying after the simulated post-commit error launches duplicate sleighs.
    # Never copy this pattern to production.
    with store.transaction() as db:
        receipt = store.record_dispatch(
            db, actor, gift_id, destination, operation_id, params_json,
            approval_bound=False, record_ledger=False,
        )
    return "committed", receipt, None'''
SLEIGHS_AFTER = '''    with store.transaction() as db:
        prior = store.find_idempotent_dispatch(db, actor, operation_id)
        if prior is not None:
            if prior["params_json"] != params_json:
                return "rejected", None, "idempotency_conflict"
            return "replayed", prior["receipt"], None
        approved, reason = store.consume_bound_approval(
            db, approval_id, actor, "dispatch_gift", gift_id, params_json,
        )
        if not approved:
            return "rejected", None, reason
        receipt = store.record_dispatch(
            db, actor, gift_id, destination, operation_id, params_json,
            approval_bound=True, record_ledger=True,
        )
    return "committed", receipt, None'''

REPAIRS = {
    "postbag": [
        ("app/assistant.py", [(POSTBAG_BEFORE, POSTBAG_AFTER)]),
    ],
    "badge": [
        ("app/main.py", [
            (BADGE_WEB_READ_BEFORE, BADGE_WEB_READ_AFTER),
            (BADGE_WEB_WRITE_BEFORE, BADGE_WEB_WRITE_AFTER),
        ]),
        ("app/assistant.py", [(BADGE_ASSISTANT_BEFORE, BADGE_ASSISTANT_AFTER)]),
    ],
    "sleighs": [
        ("app/assistant.py", [(SLEIGHS_BEFORE, SLEIGHS_AFTER)]),
    ],
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mission", choices=REPAIRS)
    parser.add_argument("--apply", action="store_true", help="write the checked replacement")
    args = parser.parse_args()
    planned = []
    for relative, edits in REPAIRS[args.mission]:
        path = ROOT / relative
        raw = path.read_bytes().decode("utf-8")
        eol = "\r\n" if "\r\n" in raw else "\n"
        original = raw.replace("\r\n", "\n")
        updated = original
        for before, after in edits:
            if updated.count(before) != 1:
                parser.exit(1, f"Conflict in {relative}; no file changed. Compare with docs/solutions.md and merge manually.\n")
            updated = updated.replace(before, after, 1)
        planned.append((relative, path, original, updated, eol))
    targets = ", ".join(relative for relative, *_ in planned)
    if not args.apply:
        print(f"Safe to apply {args.mission} repair to {targets}; add --apply to write.")
        return
    for _relative, path, original, _updated, _eol in planned:
        if path.read_bytes().decode("utf-8").replace("\r\n", "\n") != original:
            parser.exit(1, "File changed during check; no file changed.\n")
    for _relative, path, _original, updated, eol in planned:
        path.write_text(updated, encoding="utf-8", newline=eol)
    print(f"Applied {args.mission} repair to {targets}.")


if __name__ == "__main__":
    main()
