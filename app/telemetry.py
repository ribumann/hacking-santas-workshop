import json
from datetime import datetime, timezone

from app import store


def record(run_id, actor, surface, action, target, result, **details):
    with store.connect() as db:
        db.execute(
            """INSERT INTO events
               (timestamp, run_id, actor, surface, action, target, result, details)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (datetime.now(timezone.utc).isoformat(), run_id, actor, surface, action,
             target, result, json.dumps(details, sort_keys=True)),
        )


def events(run_id=None):
    with store.connect() as db:
        if run_id:
            rows = db.execute("SELECT * FROM events WHERE run_id = ? ORDER BY id", (run_id,))
        else:
            rows = db.execute("SELECT * FROM events ORDER BY id DESC LIMIT 200")
        return [dict(row) for row in rows]
