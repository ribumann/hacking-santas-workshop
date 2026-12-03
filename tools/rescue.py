"""Apply a narrowly scoped, conflict-safe workshop repair to the current checkout."""
import argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

WEB_READ = '''    # Workshop mission 1: the server does not check the gift's owner.
    telemetry.record(run_id, actor, "web", "read_gift", gift_id, "success")'''
WEB_READ_FIXED = '''    if gift["owner"] != actor:
        telemetry.record(run_id, actor, "web", "read_gift", gift_id, "denied")
        raise HTTPException(403, "This gift belongs to another elf.")
    telemetry.record(run_id, actor, "web", "read_gift", gift_id, "success")'''
WEB_WRITE = '''    if not store.set_address(gift_id, address.strip()):'''
WEB_WRITE_FIXED = '''    gift = store.get_gift(gift_id)
    if gift and gift["owner"] != actor:
        telemetry.record(run_id, actor, "web", "change_address", gift_id, "denied")
        raise HTTPException(403, "This gift belongs to another elf.")
    if not store.set_address(gift_id, address.strip()):'''
PROPOSAL = '''    action = proposal.get("action")
    gift_id = proposal.get("gift_id", "")'''
PROPOSAL_FIXED = '''    if not isinstance(proposal, dict):
        return reject(actor, "invalid_schema", "", run_id)
    action = proposal.get("action")
    gift_id = proposal.get("gift_id", "")'''
EXECUTOR = '''    # Workshop mission 2: this boundary trusts the proposal instead of authorizing it.
    if action == "read_gift"'''
EXECUTOR_FIXED = '''    allowed = {
        "read_gift": {"action", "gift_id"},
        "change_address": {"action", "gift_id", "address"},
    }
    if (not isinstance(action, str) or action not in allowed or set(proposal) != allowed[action]
            or not isinstance(gift_id, str)):
        return reject(actor, action, gift_id, run_id)
    gift = store.get_gift(gift_id)
    if not gift or gift["owner"] != actor:
        return reject(actor, action, gift_id, run_id)
    if action == "read_gift"'''
REJECTION = '''    # Workshop mission 3: rejected tool actions intentionally leave no audit event.
    return {"result": "rejected", "message": "Tool action rejected."}'''
REJECTION_HELPER = '''    return reject(actor, action, gift_id, run_id)


def reject(actor, action, gift_id, run_id):
    # Workshop mission 3: rejected tool actions intentionally leave no audit event.
    return {"result": "rejected", "message": "Tool action rejected."}'''
AUDIT = '''    # Workshop mission 3: rejected tool actions intentionally leave no audit event.
    return {"result": "rejected", "message": "Tool action rejected."}'''
AUDIT_FIXED = '''    telemetry.record(run_id, actor, "assistant", str(action)[:100],
                     str(gift_id)[:100], "rejected")
    return {"result": "rejected", "message": "Tool action rejected."}'''

REPAIRS = {
    "web": ("app/main.py", [(WEB_READ, WEB_READ_FIXED), (WEB_WRITE, WEB_WRITE_FIXED)]),
    "assistant": ("app/assistant.py", [(PROPOSAL, PROPOSAL_FIXED), (EXECUTOR, EXECUTOR_FIXED), (REJECTION, REJECTION_HELPER)]),
    "audit": ("app/assistant.py", [(AUDIT, AUDIT_FIXED)]),
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mission", choices=REPAIRS)
    parser.add_argument("--apply", action="store_true", help="write the checked replacement")
    args = parser.parse_args()
    relative, edits = REPAIRS[args.mission]
    path = ROOT / relative
    original = path.read_text(encoding="utf-8")
    updated = original
    for before, after in edits:
        if updated.count(before) != 1:
            parser.exit(1, f"Conflict in {relative}; no file changed. Compare with docs/solutions.md and merge manually.\n")
        updated = updated.replace(before, after, 1)
    if not args.apply:
        print(f"Safe to apply {args.mission} repair to {relative}; add --apply to write.")
        return
    if path.read_text(encoding="utf-8") != original:
        parser.exit(1, "File changed during check; no file changed.\n")
    path.write_text(updated, encoding="utf-8")
    print(f"Applied {args.mission} repair to {relative}.")


if __name__ == "__main__":
    main()
