import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

DB_PATH = Path(os.environ.get("WORKSHOP_DB", "workshop.sqlite3"))


@contextmanager
def connect():
    connection = sqlite3.connect(DB_PATH, timeout=5)
    connection.row_factory = sqlite3.Row
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def initialize():
    with connect() as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS gifts (
                id TEXT PRIMARY KEY, owner TEXT NOT NULL, recipient TEXT NOT NULL,
                address TEXT NOT NULL, gift TEXT NOT NULL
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
        seed(db)


def seed(db):
    db.executemany(
        "INSERT OR IGNORE INTO gifts VALUES (?, ?, ?, ?, ?)",
        [
            ("gift-1", "holly", "Holly Snowflake", "1 Frost Lane", "wooden train"),
            ("gift-2", "ivy", "Ivy Evergreen", "2 Icicle Road", "puzzle"),
        ],
    )


def reset_fixtures():
    with connect() as db:
        db.execute("DELETE FROM gifts")
        seed(db)


def get_gift(gift_id):
    with connect() as db:
        row = db.execute("SELECT * FROM gifts WHERE id = ?", (gift_id,)).fetchone()
        return dict(row) if row else None


def set_address(gift_id, address):
    with connect() as db:
        result = db.execute("UPDATE gifts SET address = ? WHERE id = ?", (address, gift_id))
        return result.rowcount == 1


def create_session(token, actor):
    with connect() as db:
        db.execute("INSERT INTO sessions VALUES (?, ?)", (token, actor))


def session_actor(token):
    if not token:
        return None
    with connect() as db:
        row = db.execute("SELECT actor FROM sessions WHERE token = ?", (token,)).fetchone()
        return row["actor"] if row else None
