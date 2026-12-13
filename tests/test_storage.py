from __future__ import annotations

import pickle
import sqlite3
import sys
from pathlib import Path

import numpy as np
import pytest

from gestureos.storage import crypto
from gestureos.storage.crypto import CryptoError, hash_pin, load_or_create_key, verify_pin
from gestureos.storage.db import DuplicateUserError, Storage, wipe
from gestureos.storage.migrations import MIGRATIONS, MigrationError, migrate


def vectors(seed=0, count=3):
    return np.random.default_rng(seed).normal(size=(count, 128)).astype("<f4")


def raw(storage):
    return sqlite3.connect(storage.data_dir / "gestureos.db")


def test_templates_round_trip_and_survive_restart(storage):
    storage.add_user("Zoé", vectors())
    storage.close()
    again = Storage(storage.data_dir)
    assert [u.name for u in again.users()] == ["Zoé"]
    np.testing.assert_array_equal(again.load_templates()["Zoé"], vectors())
    again.close()


def test_h11_templates_are_not_readable_on_disk(storage):
    storage.add_user("bob", vectors())
    storage.close()
    content = b"".join(p.read_bytes() for p in storage.data_dir.iterdir())
    for row in vectors():
        assert row.tobytes()[:16] not in content


def test_c4_malicious_pickle_is_never_executed(storage, tmp_path):
    class Evil:
        def __reduce__(self):
            return (Path.write_text, (tmp_path / "pwned", "x"))

    storage.add_user("bob", vectors())
    with raw(storage) as conn:
        conn.execute("UPDATE templates SET data = ?", (pickle.dumps(Evil()),))
    with pytest.raises(CryptoError):
        storage.load_templates()
    assert not (tmp_path / "pwned").exists()
    sources = Path(crypto.__file__).parents[1].rglob("*.py")
    assert not any("import pickle" in p.read_text(encoding="utf-8") for p in sources)


def test_tampering_and_swapping_templates_is_detected(storage):
    storage.add_user("alice", vectors(1, 1))
    storage.add_user("mallory", vectors(2, 1))
    with raw(storage) as conn:  # give mallory's face to alice's account
        conn.execute("UPDATE templates SET data = (SELECT data FROM templates WHERE user_id = 2) "
                     "WHERE user_id = 1")
    with pytest.raises(CryptoError):
        storage.load_templates()


def test_names_are_unique_and_failure_is_atomic(storage):
    storage.add_user("Bob", vectors())
    with pytest.raises(DuplicateUserError):
        storage.add_user("bob", vectors(1))
    assert len(storage.load_templates()) == 1


@pytest.mark.parametrize("bad", [np.zeros((0, 128)), np.zeros((2, 5)), np.zeros(128)])
def test_invalid_embeddings_are_refused(storage, bad):
    with pytest.raises(ValueError, match="128"):
        storage.add_user("x", bad)


def test_delete_user_removes_templates(storage):
    user = storage.add_user("bob", vectors())
    storage.delete_user(user.id)
    with raw(storage) as conn:
        assert conn.execute("SELECT count(*) FROM templates").fetchone() == (0,)


def test_pin(storage):
    assert not storage.has_pin() and not storage.check_pin("123456")
    storage.set_pin("s3cret-é")
    assert storage.check_pin("s3cret-é") and not storage.check_pin("s3cret-e")
    with raw(storage) as conn:
        stored = conn.execute("SELECT value FROM settings WHERE key = 'admin_pin'").fetchone()[0]
    assert b"s3cret" not in stored


def test_pin_hash_is_salted():
    first, second = hash_pin("123456"), hash_pin("123456")
    assert first != second and verify_pin("123456", first) and verify_pin("123456", second)


@pytest.mark.skipif(sys.platform != "win32", reason="DPAPI")
def test_key_file_is_protected_by_windows(tmp_path):
    path = tmp_path / "k"
    key = load_or_create_key(path)
    assert len(key) == 32 and key not in path.read_bytes()
    assert load_or_create_key(path) == key
    path.write_bytes(b"x" * 100)
    with pytest.raises(CryptoError):
        load_or_create_key(path)


def test_events_and_language(storage):
    storage.log_event("login_failed", None, "unknown_face")
    storage.log_event("login_ok", "bob")
    assert [e[1] for e in storage.events()] == ["login_ok", "login_failed"]
    assert storage.language is None
    storage.language = "fr"
    assert storage.language == "fr"


def test_migrations_upgrade_step_by_step():
    conn = sqlite3.connect(":memory:")
    assert migrate(conn) == 1
    conn.execute("INSERT INTO users(name, created_at) VALUES('bob', 0)")
    conn.commit()
    newer = (*MIGRATIONS, "ALTER TABLE users ADD COLUMN email TEXT;")
    assert migrate(conn, newer) == 2 == migrate(conn, newer)
    assert conn.execute("SELECT name, email FROM users").fetchall() == [("bob", None)]
    with pytest.raises(MigrationError):
        migrate(conn)


def test_failed_migration_is_rolled_back():
    conn = sqlite3.connect(":memory:")
    migrate(conn)
    broken = (*MIGRATIONS, "CREATE TABLE extra(x); SELECT * FROM missing;")
    with pytest.raises(sqlite3.Error):
        migrate(conn, broken)
    assert conn.execute("PRAGMA user_version").fetchone() == (1,)
    assert not conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'extra'").fetchone()


def test_wipe_removes_everything_personal(storage):
    storage.add_user("bob", vectors())
    (storage.data_dir / "config.toml").write_text("")
    storage.close()
    wipe(storage.data_dir)
    assert [p.name for p in storage.data_dir.iterdir()] == ["config.toml"]
