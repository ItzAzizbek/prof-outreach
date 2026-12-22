"""SQLite storage for settings, campaigns, professors, messages and the activity log."""

import json
import os
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone

DB_PATH = os.environ.get(
    "OUTREACH_DB", os.path.join(os.path.dirname(os.path.dirname(__file__)), "outreach.db")
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS campaigns (
    id              INTEGER PRIMARY KEY,
    name            TEXT NOT NULL,
    universities    TEXT NOT NULL,          -- JSON list of names
    fields          TEXT NOT NULL,          -- JSON list of research fields
    per_university  INTEGER NOT NULL,
    seniority       TEXT NOT NULL,          -- 'mid_career' or 'most_cited'
    pitch           TEXT NOT NULL,
    follow_ups      INTEGER NOT NULL,
    follow_up_days  INTEGER NOT NULL,
    status          TEXT NOT NULL,          -- draft, running, paused
    discovered_at   TEXT,
    created_at      TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS professors (
    id                INTEGER PRIMARY KEY,
    campaign_id       INTEGER NOT NULL REFERENCES campaigns(id) ON DELETE CASCADE,
    source_id         TEXT NOT NULL,        -- OpenAlex author id, or 'manual:<n>'
    name              TEXT NOT NULL,
    university        TEXT NOT NULL,
    university_domain TEXT NOT NULL DEFAULT '',
    topics            TEXT NOT NULL DEFAULT '[]',
    hint_papers       TEXT NOT NULL DEFAULT '[]',
    title             TEXT NOT NULL DEFAULT '',
    department        TEXT NOT NULL DEFAULT '',
    email             TEXT NOT NULL DEFAULT '',
    email_source      TEXT NOT NULL DEFAULT '',
    homepage          TEXT NOT NULL DEFAULT '',
    research_summary  TEXT NOT NULL DEFAULT '',
    papers            TEXT NOT NULL DEFAULT '[]',
    status            TEXT NOT NULL,
    note              TEXT NOT NULL DEFAULT '',
    replied_at        TEXT,
    created_at        TEXT NOT NULL,
    updated_at        TEXT NOT NULL,
    UNIQUE (campaign_id, source_id)
);
CREATE TABLE IF NOT EXISTS messages (
    id            INTEGER PRIMARY KEY,
    professor_id  INTEGER NOT NULL REFERENCES professors(id) ON DELETE CASCADE,
    step          INTEGER NOT NULL,         -- 0 is the first email, 1.. are follow-ups
    subject       TEXT NOT NULL DEFAULT '',
    body          TEXT NOT NULL DEFAULT '',
    message_id    TEXT NOT NULL DEFAULT '',
    status        TEXT NOT NULL,            -- scheduled, sent, failed, cancelled
    due_at        TEXT NOT NULL,
    sent_at       TEXT,
    sent_to       TEXT NOT NULL DEFAULT '',
    error         TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS activity (
    id          INTEGER PRIMARY KEY,
    created_at  TEXT NOT NULL,
    level       TEXT NOT NULL,              -- info, success, error
    text        TEXT NOT NULL
);
"""

_lock = threading.RLock()


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


@contextmanager
def connect():
    """Yield a connection inside a transaction. One writer at a time."""
    with _lock:
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()


def init_db() -> None:
    with connect() as conn:
        conn.executescript(SCHEMA)
    os.chmod(DB_PATH, 0o600)  # holds the Gmail app password and API keys


def row_to_dict(row: sqlite3.Row, json_fields=()) -> dict:
    item = dict(row)
    for field in json_fields:
        item[field] = json.loads(item[field])
    return item


def log(text: str, level: str = "info") -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO activity (created_at, level, text) VALUES (?, ?, ?)",
            (now_iso(), level, text),
        )
