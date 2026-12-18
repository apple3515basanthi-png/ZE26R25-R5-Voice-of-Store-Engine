"""Versioned SQLite persistence for newly submitted feedback only."""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1


class IdempotencyConflict(ValueError):
    """An idempotency key was reused for a different feedback payload."""


class SQLiteFeedbackStore:
    """Small synchronous store; callers execute its methods in a threadpool."""

    def __init__(self, database_path: Path):
        self.database_path = Path(database_path)

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.database_path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA journal_mode = WAL")
        return connection

    @contextmanager
    def _connection(self):
        """Commit or roll back one unit of work, then always close the handle."""
        connection = self._connect()
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def initialize(self) -> None:
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connection() as connection:
            connection.execute("CREATE TABLE IF NOT EXISTS schema_version (version INTEGER NOT NULL)")
            row = connection.execute("SELECT version FROM schema_version LIMIT 1").fetchone()
            if row is not None and row["version"] > SCHEMA_VERSION:
                raise RuntimeError("Application database schema is newer than this API")
            connection.executescript("""
                CREATE TABLE IF NOT EXISTS live_feedback (
                    feedback_id TEXT PRIMARY KEY,
                    text TEXT NOT NULL,
                    channel TEXT,
                    rating INTEGER CHECK (rating IS NULL OR rating BETWEEN 1 AND 5),
                    created_at TEXT NOT NULL,
                    submitted_at TEXT NOT NULL,
                    store_id_original TEXT,
                    store_id_resolved TEXT,
                    store_id_provenance TEXT NOT NULL,
                    region TEXT,
                    issue_type_id TEXT NOT NULL,
                    issue_type TEXT NOT NULL,
                    severity TEXT NOT NULL,
                    actionable INTEGER NOT NULL CHECK (actionable IN (0, 1)),
                    owner_function TEXT NOT NULL,
                    escalation_level TEXT NOT NULL,
                    priority_rank INTEGER NOT NULL,
                    operational_task_created INTEGER NOT NULL CHECK (operational_task_created IN (0, 1)),
                    recommended_action TEXT NOT NULL,
                    suggested_response_target TEXT NOT NULL,
                    confidence_json TEXT NOT NULL,
                    provenance TEXT NOT NULL DEFAULT 'live_unscored',
                    idempotency_key TEXT UNIQUE,
                    request_fingerprint TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_live_feedback_created ON live_feedback(created_at DESC, feedback_id);
                CREATE INDEX IF NOT EXISTS idx_live_feedback_store ON live_feedback(store_id_resolved);
                CREATE INDEX IF NOT EXISTS idx_live_feedback_issue ON live_feedback(issue_type_id);
            """)
            if row is None:
                connection.execute("INSERT INTO schema_version(version) VALUES (?)", (SCHEMA_VERSION,))
            elif row["version"] < SCHEMA_VERSION:
                # Future migrations belong here; never silently accept unknown layouts.
                raise RuntimeError(f"No migration path from schema version {row['version']}")

    @staticmethod
    def _to_dict(row: sqlite3.Row) -> dict[str, Any]:
        value = dict(row)
        value["actionable"] = bool(value["actionable"])
        value["operational_task_created"] = bool(value["operational_task_created"])
        value["confidence"] = json.loads(value.pop("confidence_json"))
        value.pop("idempotency_key", None)
        value.pop("request_fingerprint", None)
        value["created_by"] = None
        value["persisted"] = True
        value["source"] = "live"
        return value

    def insert(self, record: dict[str, Any], idempotency_key: str | None, fingerprint: str) -> tuple[dict[str, Any], bool]:
        """Atomically insert one row or return the previous idempotent result."""
        now = datetime.now(timezone.utc).isoformat()
        values = (
            record["feedback_id"], record["text"], record.get("channel"), record.get("rating"),
            record["created_at"], now, record.get("store_id_original"), record.get("store_id_resolved"),
            record["store_id_provenance"], record.get("region"), record["issue_type_id"], record["issue_type"],
            record["severity"], int(record["actionable"]), record["owner_function"], record["escalation_level"],
            record["priority_rank"], int(record["operational_task_created"]), record["recommended_action"],
            record["suggested_response_target"], json.dumps(record["confidence"], ensure_ascii=False),
            "live_unscored", idempotency_key, fingerprint,
        )
        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            if idempotency_key:
                prior = connection.execute("SELECT * FROM live_feedback WHERE idempotency_key=?", (idempotency_key,)).fetchone()
                if prior:
                    if prior["request_fingerprint"] != fingerprint:
                        raise IdempotencyConflict("Idempotency-Key was already used with a different request")
                    return self._to_dict(prior), False
            connection.execute("""
                INSERT INTO live_feedback VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """, values)
            row = connection.execute("SELECT * FROM live_feedback WHERE feedback_id=?", (record["feedback_id"],)).fetchone()
            return self._to_dict(row), True

    def get(self, feedback_id: str) -> dict[str, Any] | None:
        with self._connection() as connection:
            row = connection.execute("SELECT * FROM live_feedback WHERE feedback_id=?", (feedback_id,)).fetchone()
            return self._to_dict(row) if row else None

    def get_idempotent(self, idempotency_key: str, fingerprint: str) -> dict[str, Any] | None:
        with self._connection() as connection:
            row = connection.execute("SELECT * FROM live_feedback WHERE idempotency_key=?", (idempotency_key,)).fetchone()
        if row is None:
            return None
        if row["request_fingerprint"] != fingerprint:
            raise IdempotencyConflict("Idempotency-Key was already used with a different request")
        return self._to_dict(row)

    def list(self, filters: dict[str, Any], limit: int, offset: int) -> tuple[list[dict[str, Any]], int]:
        clauses: list[str] = []
        params: list[Any] = []
        for field, column in (("region", "region"), ("store_id", "store_id_resolved"), ("severity", "severity")):
            if filters.get(field) is not None:
                clauses.append(f"{column} = ?")
                params.append(filters[field])
        if filters.get("actionable") is not None:
            clauses.append("actionable = ?")
            params.append(int(filters["actionable"]))
        if filters.get("week_start"):
            clauses.append("date(created_at, '-' || ((CAST(strftime('%w', created_at) AS INTEGER) + 6) % 7) || ' days') = ?")
            params.append(filters["week_start"])
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        with self._connection() as connection:
            total = connection.execute("SELECT COUNT(*) FROM live_feedback" + where, params).fetchone()[0]
            rows = connection.execute(
                "SELECT * FROM live_feedback" + where + " ORDER BY submitted_at DESC, feedback_id LIMIT ? OFFSET ?",
                (*params, limit, offset),
            ).fetchall()
        return [self._to_dict(row) for row in rows], int(total)

    def all_records(self) -> list[dict[str, Any]]:
        return self.list({}, limit=1000000, offset=0)[0]
