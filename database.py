import sqlite3
import numpy as np
import pickle
import os
from models import User

class DatabaseManager:
    def __init__(self, db_path="data/gestureos.db"):
        os.makedirs("data", exist_ok=True)
        self.db_path = db_path
        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self._create_tables()

    def _create_tables(self):
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                name            TEXT    NOT NULL,
                face_encoding   BLOB,
                custom_gestures TEXT,
                sensitivity     REAL    DEFAULT 1.0
            )
        """)
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS access_logs (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                user_name  TEXT,
                event      TEXT,
                timestamp  DATETIME DEFAULT CURRENT_TIMESTAMP
            )
        """)
        self.conn.commit()

    def add_user(self, user):
        encoding_blob  = pickle.dumps(user.face_encoding)
        gestures_str   = str(user.custom_gestures)
        self.conn.execute(
            "INSERT INTO users (name, face_encoding, custom_gestures, sensitivity) VALUES (?,?,?,?)",
            (user.name, encoding_blob, gestures_str, user.sensitivity)
        )
        self.conn.commit()
        print(f"✅ User '{user.name}' saved to database!")

    def get_all_users(self):
        rows = self.conn.execute(
            "SELECT id, name, face_encoding, sensitivity FROM users"
        ).fetchall()
        users = []
        for row in rows:
            encoding = pickle.loads(row[2])
            users.append(User(row[0], row[1], encoding, sensitivity=row[3]))
        return users

    def get_encoding(self, name):
        row = self.conn.execute(
            "SELECT face_encoding FROM users WHERE name=?", (name,)
        ).fetchone()
        return pickle.loads(row[0]) if row else None

    def log_access(self, event, user_name="unknown"):
        self.conn.execute(
            "INSERT INTO access_logs (user_name, event) VALUES (?,?)",
            (user_name, event)
        )
        self.conn.commit()
