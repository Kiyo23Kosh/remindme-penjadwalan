"""Database SQLite: pengguna, tugas, dan catatan pengingat terkirim."""
import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    name          TEXT NOT NULL,
    email         TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tasks (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id   INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title     TEXT NOT NULL,
    course    TEXT NOT NULL DEFAULT '',
    notes     TEXT NOT NULL DEFAULT '',
    deadline  TEXT NOT NULL,              -- waktu WIB: YYYY-MM-DDTHH:MM
    reminders TEXT NOT NULL,              -- jam sebelum deadline, mis. 72,24,3
    done      INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS sent_reminders (
    task_id INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    hours   INTEGER NOT NULL,
    sent_at TEXT NOT NULL,
    skipped INTEGER NOT NULL DEFAULT 0,  -- 1 = digabung ke email lain
    PRIMARY KEY (task_id, hours)
);
"""


def connect(path):
    conn = sqlite3.connect(path, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = connect(path)
    conn.executescript(SCHEMA)
    conn.close()
