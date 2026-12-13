"""The only data-access layer: users, encrypted templates, settings, lockouts, audit log."""

from __future__ import annotations

import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .crypto import CryptoError, TemplateCipher, hash_pin, load_or_create_key, verify_pin
from .migrations import migrate

EMBEDDING_SIZE = 128
_EVENTS_KEPT = 5000


class DuplicateUserError(ValueError):
    """A user with this name already exists."""


@dataclass(frozen=True)
class User:
    id: int
    name: str


class Storage:
    """SQLite storage in ``data_dir``. Use it from a single thread."""

    def __init__(self, data_dir: Path) -> None:
        self.data_dir = data_dir
        data_dir.mkdir(parents=True, exist_ok=True)
        self._cipher = TemplateCipher(load_or_create_key(data_dir / "template.key"))
        self._conn = sqlite3.connect(data_dir / "gestureos.db")
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._conn.execute("PRAGMA secure_delete = ON")  # overwrite deleted templates
        migrate(self._conn)

    def close(self) -> None:
        self._conn.close()

    # -- users ---------------------------------------------------------------
    def users(self) -> list[User]:
        rows = self._conn.execute("SELECT id, name FROM users ORDER BY name")
        return [User(*row) for row in rows]

    def add_user(self, name: str, embeddings: np.ndarray) -> User:
        """Store a user and ``n x 128`` embeddings atomically."""
        data = np.asarray(embeddings, dtype="<f4")
        if data.ndim != 2 or data.shape[1] != EMBEDDING_SIZE or not len(data):
            raise ValueError("embeddings must be a non-empty n x 128 array")
        try:
            with self._conn:
                cursor = self._conn.execute(
                    "INSERT INTO users(name, created_at) VALUES(?, ?)", (name, time.time()))
                user = User(int(cursor.lastrowid or 0), name)
                self._conn.executemany(
                    "INSERT INTO templates(user_id, data) VALUES(?, ?)",
                    [(user.id, self._cipher.encrypt(row.tobytes(), f"user:{user.id}"))
                     for row in data])
        except sqlite3.IntegrityError as exc:
            raise DuplicateUserError(name) from exc
        return user

    def delete_user(self, user_id: int) -> None:
        with self._conn:
            self._conn.execute("DELETE FROM users WHERE id = ?", (user_id,))

    def load_templates(self) -> dict[str, np.ndarray]:
        """Decrypt all templates: user name -> ``n x 128`` array."""
        result: dict[str, list[np.ndarray]] = {}
        rows = self._conn.execute(
            "SELECT u.id, u.name, t.data FROM templates t JOIN users u ON u.id = t.user_id")
        for user_id, name, blob in rows:
            plain = self._cipher.decrypt(blob, f"user:{user_id}")
            if len(plain) != EMBEDDING_SIZE * 4:
                raise CryptoError("unexpected template size")
            result.setdefault(name, []).append(np.frombuffer(plain, dtype="<f4"))
        return {name: np.stack(rows) for name, rows in result.items()}

    # -- settings ------------------------------------------------------------
    def _get(self, key: str) -> bytes | None:
        row = self._conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return bytes(row[0]) if row else None

    def _set(self, key: str, value: bytes) -> None:
        with self._conn:
            self._conn.execute(
                "INSERT INTO settings(key, value) VALUES(?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key, value))

    @property
    def language(self) -> str | None:
        value = self._get("language")
        return value.decode() if value else None

    @language.setter
    def language(self, value: str) -> None:
        self._set("language", value.encode())

    def has_pin(self) -> bool:
        return self._get("admin_pin") is not None

    def set_pin(self, pin: str) -> None:
        self._set("admin_pin", hash_pin(pin))

    def check_pin(self, pin: str) -> bool:
        stored = self._get("admin_pin")
        return stored is not None and verify_pin(pin, stored)

    # -- lockouts ------------------------------------------------------------
    def get_lockout(self, scope: str) -> tuple[int, float]:
        """Return ``(failures, locked_until)``."""
        row = self._conn.execute(
            "SELECT failures, locked_until FROM lockouts WHERE scope = ?", (scope,)).fetchone()
        return (int(row[0]), float(row[1])) if row else (0, 0.0)

    def set_lockout(self, scope: str, failures: int, locked_until: float) -> None:
        with self._conn:
            self._conn.execute("INSERT OR REPLACE INTO lockouts VALUES(?, ?, ?)",
                               (scope, failures, locked_until))

    # -- audit log -----------------------------------------------------------
    def log_event(self, event: str, user: str | None = None, detail: str = "") -> None:
        with self._conn:
            cursor = self._conn.execute(
                "INSERT INTO events(ts, event, user, detail) VALUES(?, ?, ?, ?)",
                (time.time(), event, user, detail))
            self._conn.execute("DELETE FROM events WHERE id <= ?",
                               ((cursor.lastrowid or 0) - _EVENTS_KEPT,))

    def events(self, limit: int = 100) -> list[tuple[float, str, str | None, str]]:
        return list(self._conn.execute(
            "SELECT ts, event, user, detail FROM events ORDER BY id DESC LIMIT ?", (limit,)))


def wipe(data_dir: Path) -> list[Path]:
    """Delete every file holding personal data (the configuration is kept)."""
    removed = []
    candidates = [data_dir / name for name in
                  ("gestureos.db", "gestureos.db-journal", "gestureos.db-wal", "gestureos.db-shm",
                   "template.key")]
    for path in candidates:
        if path.exists():
            path.unlink()
            removed.append(path)
    return removed
