"""SQLite persistence for confirmed ipo_valuation memos."""

from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path
from typing import Any

DEFAULT_DB = "ipo_valuation.db"


def db_path() -> Path:
    return Path(os.getenv("IPO_VALUATION_DB", DEFAULT_DB)).expanduser()


class MemoStore:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or db_path()
        if self.path.parent != Path("."):
            self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            self._ensure_schema(conn)
            conn.commit()

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path)

    def _ensure_schema(self, conn: sqlite3.Connection) -> None:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS memos (
                memo_id TEXT PRIMARY KEY,
                case_id TEXT NOT NULL,
                input_sha256 TEXT NOT NULL,
                output_sha256 TEXT NOT NULL,
                record_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                UNIQUE(case_id, input_sha256, output_sha256)
            )
            """
        )
        row = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'memos'"
        ).fetchone()
        if row and "output_sha256" not in (row[0] or ""):
            conn.execute("ALTER TABLE memos RENAME TO memos_old")
            conn.execute(
                """
                CREATE TABLE memos (
                    memo_id TEXT PRIMARY KEY,
                    case_id TEXT NOT NULL,
                    input_sha256 TEXT NOT NULL,
                    output_sha256 TEXT NOT NULL,
                    record_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    UNIQUE(case_id, input_sha256, output_sha256)
                )
                """
            )
            old_rows = conn.execute(
                "SELECT memo_id, case_id, input_sha256, record_json, created_at "
                "FROM memos_old"
            ).fetchall()
            for memo_id, case_id, input_sha256, record_json, created_at in old_rows:
                try:
                    output_sha256 = str(json.loads(record_json).get("model_output_sha256", ""))
                except (TypeError, ValueError, json.JSONDecodeError):
                    output_sha256 = ""
                conn.execute(
                    "INSERT OR IGNORE INTO memos "
                    "(memo_id, case_id, input_sha256, output_sha256, record_json, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (memo_id, case_id, input_sha256, output_sha256, record_json, created_at),
                )
            conn.execute("DROP TABLE memos_old")

    def save(self, record: dict[str, Any]) -> dict[str, Any]:
        payload = json.dumps(record, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        output_sha256 = str(record["model_output_sha256"])
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO memos
                (memo_id, case_id, input_sha256, output_sha256, record_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(case_id, input_sha256, output_sha256) DO NOTHING
                """,
                (
                    record["memo_id"],
                    record["case_id"],
                    record["input_sha256"],
                    output_sha256,
                    payload,
                    record["created_at"],
                ),
            )
            conn.commit()
            row = conn.execute(
                "SELECT record_json FROM memos WHERE case_id = ? AND input_sha256 = ? "
                "AND output_sha256 = ?",
                (record["case_id"], record["input_sha256"], output_sha256),
            ).fetchone()
        if not row:
            raise RuntimeError("memo was not persisted")
        return json.loads(row[0])

    def get(self, memo_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT record_json FROM memos WHERE memo_id = ?", (memo_id,)
            ).fetchone()
        return json.loads(row[0]) if row else None

    def list(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT record_json FROM memos ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
        return [json.loads(row[0]) for row in rows]
