"""Tiny database helper. Every other file talks to SQLite through these functions."""
import sqlite3
from datetime import datetime

from config import DB_PATH

SCHEMA_FILE = DB_PATH.parent / "database" / "schema.sql"


def now_str() -> str:
    """Current local time as text, e.g. '2026-12-03 14:05:09'."""
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row          # lets us read columns by name
    conn.execute("PRAGMA foreign_keys = ON")  # enforce relationships between tables
    return conn


def init_db() -> None:
    """Create all tables if they do not exist yet."""
    with get_conn() as conn:
        conn.executescript(SCHEMA_FILE.read_text(encoding="utf-8"))


def query(sql: str, params: tuple = ()) -> list[dict]:
    """Run a SELECT and return a list of dictionaries."""
    conn = get_conn()
    try:
        return [dict(r) for r in conn.execute(sql, params).fetchall()]
    finally:
        conn.close()


def query_one(sql: str, params: tuple = ()) -> dict | None:
    rows = query(sql, params)
    return rows[0] if rows else None


def execute(sql: str, params: tuple = ()) -> int:
    """Run an INSERT/UPDATE/DELETE. Returns the new row id."""
    conn = get_conn()
    try:
        with conn:  # commits on success, rolls back on error
            cur = conn.execute(sql, params)
            return cur.lastrowid
    finally:
        conn.close()


def log_activity(user_id, action: str, entity: str = None, entity_id: int = None, details: str = "") -> None:
    """Write one line to the activity history (shown to admins)."""
    execute(
        "INSERT INTO activity_logs (user_id, action, entity, entity_id, details) VALUES (?,?,?,?,?)",
        (user_id, action, entity, entity_id, details),
    )
