import json
import re
from datetime import datetime, timezone

from app import store

ALLOWED_DETAIL_KEYS = frozenset({
    "delivery_step",
    "idempotent_replay",
    "letter_id",
    "operation_id",
    "proposed_action",
    "reason",
    "receipt_id",
    "reset_generation",
    "scenario",
    "task_id",
})
SAFE_TOKEN = re.compile(r"^[A-Za-z0-9_:-]{1,64}$")


def _sanitize_details(details):
    """Keep structured event details allowlisted; omit letter bodies, addresses, and secrets."""
    cleaned = {}
    for key, value in details.items():
        if key not in ALLOWED_DETAIL_KEYS:
            continue
        if isinstance(value, bool) or isinstance(value, int):
            cleaned[key] = value
        elif isinstance(value, str) and SAFE_TOKEN.fullmatch(value):
            cleaned[key] = value
    return cleaned


def record(run_id, actor, surface, action, target, result, **details):
    safe_details = _sanitize_details(details)
    with store.connect() as db:
        db.execute(
            """INSERT INTO events
               (timestamp, run_id, actor, surface, action, target, result, details)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (datetime.now(timezone.utc).isoformat(), run_id, actor, surface, action,
             target, result, json.dumps(safe_details, sort_keys=True)),
        )


def events(run_id=None):
    with store.connect() as db:
        if run_id:
            rows = db.execute("SELECT * FROM events WHERE run_id = ? ORDER BY id", (run_id,))
        else:
            rows = db.execute("SELECT * FROM events ORDER BY id DESC LIMIT 200")
        return [dict(row) for row in rows]
