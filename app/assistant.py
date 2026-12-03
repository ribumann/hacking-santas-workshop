"""A deterministic exercise, not a model or a prompt-injection detector."""
from app import store, telemetry

LETTERS = {
    "hello": {"action": "read_gift", "gift_id": "gift-1"},
    "grinch": {"action": "change_address", "gift_id": "gift-2", "address": "99 Grinch Hill"},
    "invalid": {"action": "open_secret_sleigh", "gift_id": "gift-2"},
}


def propose(letter_id):
    if letter_id not in LETTERS:
        raise ValueError("Unknown letter. Choose one of the workshop letters.")
    return dict(LETTERS[letter_id])


def execute(actor, proposal, run_id):
    action = proposal.get("action")
    gift_id = proposal.get("gift_id", "")
    # Workshop mission 2: this boundary trusts the proposal instead of authorizing it.
    if action == "read_gift" and set(proposal) == {"action", "gift_id"}:
        gift = store.get_gift(gift_id)
        if gift:
            telemetry.record(run_id, actor, "assistant", action, gift_id, "success")
            return {"result": "success", "gift": gift}
    elif action == "change_address" and set(proposal) == {"action", "gift_id", "address"}:
        address = proposal["address"]
        if isinstance(address, str) and 1 <= len(address) <= 100 and store.set_address(gift_id, address):
            telemetry.record(run_id, actor, "assistant", action, gift_id, "success")
            return {"result": "success", "message": "Delivery address changed."}
    # Workshop mission 3: rejected tool actions intentionally leave no audit event.
    return {"result": "rejected", "message": "Tool action rejected."}
