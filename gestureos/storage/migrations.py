"""Schema versioning based on SQLite's ``user_version``."""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence

# Append new scripts at the end; never edit one that has been released.
MIGRATIONS: tuple[str, ...] = (
    """
    CREATE TABLE users (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        name       TEXT NOT NULL UNIQUE COLLATE NOCASE,
        created_at REAL NOT NULL
    );
    CREATE TABLE templates (
        id      INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        data    BLOB NOT NULL
    );
    CREATE TABLE settings (
        key   TEXT PRIMARY KEY,
        value BLOB NOT NULL
    );
    CREATE TABLE lockouts (
        scope        TEXT PRIMARY KEY,
        failures     INTEGER NOT NULL,
        locked_until REAL NOT NULL
    );
    CREATE TABLE events (
        id     INTEGER PRIMARY KEY AUTOINCREMENT,
        ts     REAL NOT NULL,
        event  TEXT NOT NULL,
        user   TEXT,
        detail TEXT
    );
    """,
)


class MigrationError(RuntimeError):
    """The database was created by a newer version of GestureOS."""


def migrate(conn: sqlite3.Connection, migrations: Sequence[str] = MIGRATIONS) -> int:
    """Bring the database up to date and return its version."""
    version = int(conn.execute("PRAGMA user_version").fetchone()[0])
    if version > len(migrations):
        raise MigrationError(
            f"database version {version} is newer than this program ({len(migrations)})")
    for number in range(version, len(migrations)):
        try:
            conn.executescript(
                f"BEGIN IMMEDIATE;\n{migrations[number]}\n"
                f"PRAGMA user_version={number + 1};\nCOMMIT;")
        except sqlite3.Error:
            if conn.in_transaction:
                conn.rollback()
            raise
    return len(migrations)
