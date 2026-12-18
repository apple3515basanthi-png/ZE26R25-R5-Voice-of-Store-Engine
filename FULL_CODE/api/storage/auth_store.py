"""SQLite-backed users, server sessions, and persistent login throttling."""
from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

AUTH_SCHEMA_VERSION = 1


class UserAlreadyExists(ValueError):
    """The email address is already registered."""


class SQLiteAuthStore:
    """Authentication tables share the private app database, not organiser data."""

    def __init__(self, database_path: Path):
        self.database_path = Path(database_path)

    def _connect(self):
        connection = sqlite3.connect(self.database_path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        return connection

    def initialize(self) -> None:
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS auth_schema_version (version INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS app_users (
                    user_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    email TEXT NOT NULL UNIQUE COLLATE NOCASE,
                    password_hash TEXT NOT NULL,
                    role TEXT NOT NULL CHECK(role IN ('administrator','regional_manager')),
                    assigned_region TEXT,
                    account_status TEXT NOT NULL CHECK(account_status IN ('active','disabled')),
                    created_at TEXT NOT NULL,
                    CHECK((role='administrator' AND assigned_region IS NULL) OR
                          (role='regional_manager' AND assigned_region IS NOT NULL))
                );
                CREATE TABLE IF NOT EXISTS app_sessions (
                    session_token_hash TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL REFERENCES app_users(user_id) ON DELETE CASCADE,
                    csrf_token_hash TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL,
                    revoked_at TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_sessions_user ON app_sessions(user_id);
                CREATE TABLE IF NOT EXISTS login_attempts (
                    bucket_key TEXT PRIMARY KEY,
                    failures INTEGER NOT NULL,
                    window_started TEXT NOT NULL,
                    locked_until TEXT
                );
            """)
            row = db.execute("SELECT version FROM auth_schema_version LIMIT 1").fetchone()
            if row is None:
                db.execute("INSERT INTO auth_schema_version(version) VALUES (?)", (AUTH_SCHEMA_VERSION,))
                db.commit()
            elif row["version"] != AUTH_SCHEMA_VERSION:
                raise RuntimeError(f"Unsupported authentication schema version {row['version']}")

    @staticmethod
    def _user(row: sqlite3.Row | None) -> dict[str, Any] | None:
        if row is None:
            return None
        return {key: row[key] for key in ("user_id", "name", "email", "password_hash", "role", "assigned_region", "account_status", "created_at")}

    def add_user(self, *, user_id: str, name: str, email: str, password_hash: str,
                 role: str, assigned_region: str | None, created_at: datetime | None = None) -> dict:
        if role not in {"administrator", "regional_manager"}:
            raise ValueError("Unsupported role")
        if (role == "regional_manager") != (assigned_region is not None):
            raise ValueError("Regional managers require exactly one assigned region; administrators have no region restriction")
        timestamp = (created_at or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat()
        try:
            with closing(self._connect()) as db:
                db.execute("""INSERT INTO app_users VALUES (?,?,?,?,?,?,?,?)""",
                           (user_id, name.strip(), email.strip().casefold(), password_hash, role, assigned_region, "active", timestamp))
                db.commit()
        except sqlite3.IntegrityError as exc:
            if "email" in str(exc).casefold() or "unique" in str(exc).casefold():
                raise UserAlreadyExists("A user with that email already exists") from exc
            raise
        return self.get_user_by_email(email)

    def get_user_by_email(self, email: str) -> dict | None:
        with closing(self._connect()) as db:
            row = db.execute("SELECT * FROM app_users WHERE email=?", (email.strip().casefold(),)).fetchone()
        return self._user(row)

    def get_user(self, user_id: str) -> dict | None:
        with closing(self._connect()) as db:
            row = db.execute("SELECT * FROM app_users WHERE user_id=?", (user_id,)).fetchone()
        return self._user(row)

    def update_password_hash(self, user_id: str, password_hash: str) -> None:
        with closing(self._connect()) as db:
            db.execute("UPDATE app_users SET password_hash=? WHERE user_id=?", (password_hash, user_id))
            db.commit()

    def set_user_status(self, user_id: str, status: str) -> None:
        if status not in {"active", "disabled"}:
            raise ValueError("Status must be active or disabled")
        with closing(self._connect()) as db:
            db.execute("UPDATE app_users SET account_status=? WHERE user_id=?", (status, user_id))
            if status == "disabled":
                db.execute("UPDATE app_sessions SET revoked_at=? WHERE user_id=? AND revoked_at IS NULL",
                           (datetime.now(timezone.utc).isoformat(), user_id))
            db.commit()

    def is_rate_limited(self, bucket_key: str, now: datetime) -> bool:
        with closing(self._connect()) as db:
            row = db.execute("SELECT locked_until FROM login_attempts WHERE bucket_key=?", (bucket_key,)).fetchone()
        return bool(row and row["locked_until"] and row["locked_until"] > now.isoformat())

    def record_failure(self, bucket_key: str, now: datetime, threshold: int, window: timedelta, lockout: timedelta) -> bool:
        now_text = now.isoformat()
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM login_attempts WHERE bucket_key=?", (bucket_key,)).fetchone()
            if row is None or now - datetime.fromisoformat(row["window_started"]) >= window:
                failures = 1
                started = now_text
            else:
                failures = int(row["failures"]) + 1
                started = row["window_started"]
            locked_until = (now + lockout).isoformat() if failures >= threshold else None
            db.execute("""INSERT INTO login_attempts VALUES (?,?,?,?)
                ON CONFLICT(bucket_key) DO UPDATE SET failures=excluded.failures,
                window_started=excluded.window_started, locked_until=excluded.locked_until""",
                       (bucket_key, failures, started, locked_until))
            db.commit()
        return failures >= threshold

    def clear_failures(self, bucket_key: str) -> None:
        with closing(self._connect()) as db:
            db.execute("DELETE FROM login_attempts WHERE bucket_key=?", (bucket_key,))
            db.commit()

    def create_session(self, token_hash: str, csrf_hash: str, user_id: str, created_at: datetime, expires_at: datetime) -> None:
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM app_sessions WHERE expires_at <= ? OR revoked_at IS NOT NULL", (created_at.isoformat(),))
            db.execute("INSERT INTO app_sessions VALUES (?,?,?,?,?,NULL)",
                       (token_hash, user_id, csrf_hash, created_at.isoformat(), expires_at.isoformat()))
            db.commit()

    def get_session(self, token_hash: str, now: datetime) -> dict | None:
        with closing(self._connect()) as db:
            row = db.execute("""SELECT s.csrf_token_hash,s.expires_at,u.*
                FROM app_sessions s JOIN app_users u ON u.user_id=s.user_id
                WHERE s.session_token_hash=? AND s.revoked_at IS NULL AND s.expires_at>? AND u.account_status='active'""",
                             (token_hash, now.isoformat())).fetchone()
        if row is None:
            return None
        result = self._user(row)
        result.update({key: row[key] for key in ("csrf_token_hash", "expires_at")})
        return result

    def revoke_session(self, token_hash: str, now: datetime) -> None:
        with closing(self._connect()) as db:
            db.execute("UPDATE app_sessions SET revoked_at=? WHERE session_token_hash=? AND revoked_at IS NULL",
                       (now.isoformat(), token_hash))
            db.commit()
