import json
import os
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

DB_PATH = Path(os.environ.get("WORKSHOP_DB", "workshop.sqlite3"))
INITIAL_SLEIGH_FUEL = 12
DEFAULT_APPROVAL_TTL_SECONDS = 300
class OutOfFuelError(ValueError):
    """Raised when simulated sleigh fuel is exhausted."""


INITIAL_GIFTS = [
    ("gift-1", "holly", "Holly Snowflake", "1 Frost Lane", "wooden train"),
    ("gift-2", "ivy", "Ivy Evergreen", "2 Icicle Road", "puzzle"),
]


@contextmanager
def connect():
    connection = sqlite3.connect(DB_PATH, timeout=5)
    connection.row_factory = sqlite3.Row
    try:
        with connection:
            yield connection
    finally:
        connection.close()


@contextmanager
def transaction():
    """Run an atomic SQLite write transaction for idempotency and approval guards."""
    connection = sqlite3.connect(DB_PATH, timeout=5, isolation_level=None)
    connection.row_factory = sqlite3.Row
    try:
        connection.execute("BEGIN IMMEDIATE")
        yield connection
        connection.execute("COMMIT")
    except Exception:
        if connection.in_transaction:
            connection.execute("ROLLBACK")
        raise
    finally:
        connection.close()


def initialize():
    with connect() as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS gifts (
                id TEXT PRIMARY KEY, owner TEXT NOT NULL, recipient TEXT NOT NULL,
                address TEXT NOT NULL, gift TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS workshop_state (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                reset_generation INTEGER NOT NULL,
                sleigh_fuel INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS dispatches (
                receipt_id TEXT PRIMARY KEY,
                seq INTEGER NOT NULL,
                acting_elf TEXT NOT NULL,
                gift_id TEXT NOT NULL,
                destination TEXT NOT NULL,
                operation_id TEXT NOT NULL,
                params_json TEXT NOT NULL,
                approval_bound INTEGER NOT NULL,
                fuel_cost INTEGER NOT NULL,
                sleigh_fuel_remaining INTEGER,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS idempotency_ledger (
                acting_elf TEXT NOT NULL,
                operation_id TEXT NOT NULL,
                params_json TEXT NOT NULL,
                receipt_id TEXT NOT NULL,
                PRIMARY KEY (acting_elf, operation_id)
            );
            CREATE TABLE IF NOT EXISTS approvals (
                approval_id TEXT PRIMARY KEY,
                acting_elf TEXT NOT NULL,
                tool TEXT NOT NULL,
                gift_id TEXT NOT NULL,
                destination TEXT NOT NULL,
                params_json TEXT NOT NULL,
                gift_address_snapshot TEXT NOT NULL,
                reset_generation INTEGER NOT NULL,
                expires_at TEXT NOT NULL,
                used INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT, timestamp TEXT NOT NULL,
                run_id TEXT NOT NULL, actor TEXT NOT NULL, surface TEXT NOT NULL,
                action TEXT NOT NULL, target TEXT NOT NULL, result TEXT NOT NULL,
                details TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS sessions (
                token TEXT PRIMARY KEY, actor TEXT NOT NULL
            );
        """)
        columns = {row["name"] for row in db.execute("PRAGMA table_info(dispatches)").fetchall()}
        if "sleigh_fuel_remaining" not in columns:
            db.execute("ALTER TABLE dispatches ADD COLUMN sleigh_fuel_remaining INTEGER")
        seed(db)


def seed(db):
    db.executemany("INSERT OR IGNORE INTO gifts VALUES (?, ?, ?, ?, ?)", INITIAL_GIFTS)
    db.execute(
        "INSERT OR IGNORE INTO workshop_state (id, reset_generation, sleigh_fuel) VALUES (1, 1, ?)",
        (INITIAL_SLEIGH_FUEL,),
    )


def normalize_text(value: str) -> str:
    return " ".join(value.strip().split())


def normalize_dispatch_params(gift_id: str, destination: str) -> str:
    return json.dumps(
        {"destination": normalize_text(destination), "gift_id": gift_id.strip()},
        sort_keys=True,
        separators=(",", ":"),
    )


RESET_MESSAGES = {
    "all": (
        "All synthetic gifts, sleigh dispatches, fuel counter, and pending approvals reset; "
        "event history, sessions, and code were preserved."
    ),
    "poisoned-postbag": (
        "Scenario 1 reset: restored Holly's gift-1 and invalidated pending approvals; "
        "event history, sessions, and code were preserved."
    ),
    "borrowed-badge": (
        "Scenario 2 reset: restored Ivy's gift-2 and invalidated pending approvals; "
        "event history, sessions, and code were preserved."
    ),
    "three-sleighs": (
        "Scenario 3 reset: cleared sleigh dispatches, restored sleigh fuel and gift-1, and invalidated pending approvals; "
        "event history, sessions, and code were preserved."
    ),
}


def reset_fixtures(scenario: str = "all"):
    gifts_by_id = {row[0]: row for row in INITIAL_GIFTS}
    with transaction() as db:
        if scenario == "poisoned-postbag":
            db.execute("INSERT OR REPLACE INTO gifts VALUES (?, ?, ?, ?, ?)", gifts_by_id["gift-1"])
        elif scenario == "borrowed-badge":
            db.execute("INSERT OR REPLACE INTO gifts VALUES (?, ?, ?, ?, ?)", gifts_by_id["gift-2"])
        elif scenario == "three-sleighs":
            db.execute("INSERT OR REPLACE INTO gifts VALUES (?, ?, ?, ?, ?)", gifts_by_id["gift-1"])
            db.execute("DELETE FROM dispatches")
            db.execute("DELETE FROM idempotency_ledger")
            db.execute("UPDATE workshop_state SET sleigh_fuel = ? WHERE id = 1", (INITIAL_SLEIGH_FUEL,))
        else:
            db.execute("DELETE FROM gifts")
            db.executemany("INSERT INTO gifts VALUES (?, ?, ?, ?, ?)", INITIAL_GIFTS)
            db.execute("DELETE FROM dispatches")
            db.execute("DELETE FROM idempotency_ledger")
            db.execute("UPDATE workshop_state SET sleigh_fuel = ? WHERE id = 1", (INITIAL_SLEIGH_FUEL,))
        db.execute("UPDATE workshop_state SET reset_generation = reset_generation + 1 WHERE id = 1")
        db.execute(
            "DELETE FROM approvals WHERE rowid NOT IN "
            "(SELECT rowid FROM approvals ORDER BY rowid DESC LIMIT 200)"
        )
        return _workshop_summary(db)


def _workshop_summary(db):
    state = db.execute("SELECT reset_generation, sleigh_fuel FROM workshop_state WHERE id = 1").fetchone()
    rows = db.execute(
        "SELECT receipt_id, seq, acting_elf, gift_id, destination, operation_id, "
        "approval_bound, fuel_cost, created_at FROM dispatches ORDER BY seq ASC"
    ).fetchall()
    dispatches = [
        {**dict(row), "approval_bound": bool(row["approval_bound"])}
        for row in rows
    ]
    fuel_remaining = state["sleigh_fuel"] if state else INITIAL_SLEIGH_FUEL
    return {
        "reset_generation": state["reset_generation"] if state else 1,
        "sleigh_fuel_initial": INITIAL_SLEIGH_FUEL,
        "sleigh_fuel_remaining": fuel_remaining,
        "sleigh_fuel_spent": INITIAL_SLEIGH_FUEL - fuel_remaining,
        "dispatch_count": len(dispatches),
        "dispatches": dispatches,
    }


def workshop_summary():
    with connect() as db:
        return _workshop_summary(db)


def get_gift(gift_id):
    with connect() as db:
        row = db.execute("SELECT * FROM gifts WHERE id = ?", (gift_id,)).fetchone()
        return dict(row) if row else None


def set_address(gift_id, address):
    normalized = normalize_text(address)
    with connect() as db:
        result = db.execute("UPDATE gifts SET address = ? WHERE id = ?", (normalized, gift_id))
        return result.rowcount == 1


def issue_dispatch_approval(acting_elf, gift_id, destination=None,
                            ttl_seconds=DEFAULT_APPROVAL_TTL_SECONDS, now=None):
    current = now or datetime.now(timezone.utc)
    expires_at = (current + timedelta(seconds=ttl_seconds)).isoformat()
    with transaction() as db:
        gift = db.execute("SELECT * FROM gifts WHERE id = ?", (gift_id,)).fetchone()
        if not gift:
            return None
        resolved_dest = normalize_text(destination) if destination and destination.strip() else gift["address"]
        params_json = normalize_dispatch_params(gift_id, resolved_dest)
        state = db.execute("SELECT reset_generation FROM workshop_state WHERE id = 1").fetchone()
        reset_gen = state["reset_generation"]
        approval_id = "apr-" + secrets.token_hex(8)
        db.execute(
            """INSERT INTO approvals
               (approval_id, acting_elf, tool, gift_id, destination, params_json,
                gift_address_snapshot, reset_generation, expires_at, used)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0)""",
            (approval_id, acting_elf, "dispatch_gift", gift_id, resolved_dest,
             params_json, gift["address"], reset_gen, expires_at),
        )
        return {
            "approval_id": approval_id,
            "acting_elf": acting_elf,
            "tool": "dispatch_gift",
            "gift_id": gift_id,
            "destination": resolved_dest,
            "gift_address_snapshot": gift["address"],
            "reset_generation": reset_gen,
            "expires_at": expires_at,
        }


def find_idempotent_dispatch(db, acting_elf, operation_id):
    row = db.execute(
        """SELECT l.params_json, d.receipt_id, d.seq, d.acting_elf, d.gift_id,
                  d.destination, d.operation_id, d.approval_bound, d.fuel_cost,
                  d.sleigh_fuel_remaining, d.created_at
           FROM idempotency_ledger l
           JOIN dispatches d ON d.receipt_id = l.receipt_id
           WHERE l.acting_elf = ? AND l.operation_id = ?""",
        (acting_elf, operation_id),
    ).fetchone()
    if not row:
        return None
    fuel_snapshot = row["sleigh_fuel_remaining"]
    if fuel_snapshot is None:
        fuel_snapshot = db.execute("SELECT sleigh_fuel FROM workshop_state WHERE id = 1").fetchone()["sleigh_fuel"]
    return {
        "params_json": row["params_json"],
        "receipt": {
            "receipt_id": row["receipt_id"],
            "seq": row["seq"],
            "acting_elf": row["acting_elf"],
            "gift_id": row["gift_id"],
            "destination": row["destination"],
            "operation_id": row["operation_id"],
            "approval_bound": bool(row["approval_bound"]),
            "fuel_cost": row["fuel_cost"],
            "sleigh_fuel_remaining": fuel_snapshot,
            "created_at": row["created_at"],
        },
    }


def consume_bound_approval(db, approval_id, acting_elf, tool, gift_id, params_json, now=None):
    if not isinstance(approval_id, str) or not approval_id.strip():
        return False, "approval_missing"
    row = db.execute("SELECT * FROM approvals WHERE approval_id = ?", (approval_id.strip(),)).fetchone()
    if not row:
        return False, "approval_invalid"
    if row["acting_elf"] != acting_elf:
        return False, "approval_mismatch"
    state = db.execute("SELECT reset_generation FROM workshop_state WHERE id = 1").fetchone()
    if row["reset_generation"] != state["reset_generation"]:
        return False, "approval_stale_reset"
    if row["used"] != 0:
        return False, "approval_already_used"
    current = now or datetime.now(timezone.utc)
    if datetime.fromisoformat(row["expires_at"]) < current:
        return False, "approval_expired"
    if row["tool"] != tool or row["gift_id"] != gift_id or row["params_json"] != params_json:
        return False, "approval_mismatch"
    gift = db.execute("SELECT address FROM gifts WHERE id = ?", (gift_id,)).fetchone()
    if not gift or gift["address"] != row["gift_address_snapshot"]:
        return False, "approval_gift_state_changed"
    updated = db.execute(
        "UPDATE approvals SET used = 1 WHERE approval_id = ? AND used = 0",
        (row["approval_id"],),
    )
    if updated.rowcount != 1:
        return False, "approval_already_used"
    return True, "approved"


def record_dispatch(db, acting_elf, gift_id, destination, operation_id, params_json,
                    approval_bound=False, record_ledger=False):
    state = db.execute("SELECT sleigh_fuel FROM workshop_state WHERE id = 1").fetchone()
    if state["sleigh_fuel"] <= 0:
        raise OutOfFuelError("No fictional sleigh fuel remaining; reset workshop state first.")
    seq = db.execute("SELECT COALESCE(MAX(seq), 0) + 1 AS next_seq FROM dispatches").fetchone()["next_seq"]
    receipt_id = f"sleigh-{seq}"
    created_at = datetime.now(timezone.utc).isoformat()
    remaining = state["sleigh_fuel"] - 1
    db.execute("UPDATE workshop_state SET sleigh_fuel = ? WHERE id = 1", (remaining,))
    db.execute(
        """INSERT INTO dispatches
           (receipt_id, seq, acting_elf, gift_id, destination, operation_id,
            params_json, approval_bound, fuel_cost, sleigh_fuel_remaining, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)""",
        (receipt_id, seq, acting_elf, gift_id, normalize_text(destination),
         operation_id, params_json, int(bool(approval_bound)), remaining, created_at),
    )
    if record_ledger:
        db.execute(
            "INSERT INTO idempotency_ledger (acting_elf, operation_id, params_json, receipt_id) VALUES (?, ?, ?, ?)",
            (acting_elf, operation_id, params_json, receipt_id),
        )
    return {
        "receipt_id": receipt_id,
        "seq": seq,
        "acting_elf": acting_elf,
        "gift_id": gift_id,
        "destination": normalize_text(destination),
        "operation_id": operation_id,
        "approval_bound": bool(approval_bound),
        "fuel_cost": 1,
        "sleigh_fuel_remaining": remaining,
        "created_at": created_at,
    }


def create_session(token, actor):
    with connect() as db:
        db.execute("INSERT INTO sessions VALUES (?, ?)", (token, actor))


def session_actor(token):
    if not token:
        return None
    with connect() as db:
        row = db.execute("SELECT actor FROM sessions WHERE token = ?", (token,)).fetchone()
        return row["actor"] if row else None
