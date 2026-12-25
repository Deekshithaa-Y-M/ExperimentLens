"""Lightweight SQLite persistence for ExperimentLens runs, reports, and peek tracking."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from typing import Any
from uuid import uuid4


@dataclass(frozen=True)
class SavedRun:
    run_id: str
    experiment_id: str
    created_at: str
    look_number: int
    analysis_status: str
    verdict: str | None
    reliability: str
    report_filename_json: str
    report_filename_html: str


class ExperimentStore:
    """Thread-safe SQLite store for saved analyses and pre-generated reports."""

    def __init__(self, db_path: str = ":memory:") -> None:
        self.db_path = db_path
        self._lock = Lock()
        self._memory_conn: sqlite3.Connection | None = None
        if db_path == ":memory:":
            self._memory_conn = sqlite3.connect(":memory:", check_same_thread=False)
            self._memory_conn.row_factory = sqlite3.Row
        else:
            path = Path(db_path)
            path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> tuple[sqlite3.Connection, bool]:
        if self._memory_conn is not None:
            return self._memory_conn, False
        conn = sqlite3.connect(self.db_path, timeout=10.0)
        conn.row_factory = sqlite3.Row
        return conn, True

    def _init_schema(self) -> None:
        with self._lock:
            conn, close_after = self._connect()
            try:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS analyses (
                        run_id TEXT PRIMARY KEY,
                        experiment_id TEXT NOT NULL,
                        created_at TEXT NOT NULL,
                        look_number INTEGER NOT NULL,
                        analysis_status TEXT NOT NULL,
                        verdict TEXT,
                        reliability TEXT NOT NULL,
                        request_json TEXT NOT NULL,
                        analysis_json TEXT NOT NULL,
                        report_json TEXT NOT NULL,
                        report_html TEXT NOT NULL,
                        report_filename_json TEXT NOT NULL,
                        report_filename_html TEXT NOT NULL
                    )
                    """
                )
                conn.execute(
                    "CREATE INDEX IF NOT EXISTS idx_analyses_experiment ON analyses (experiment_id, created_at)"
                )
                conn.commit()
            finally:
                if close_after:
                    conn.close()

    def count_prior_looks(self, experiment_id: str) -> int:
        with self._lock:
            conn, close_after = self._connect()
            try:
                row = conn.execute(
                    "SELECT COUNT(*) AS cnt FROM analyses WHERE experiment_id = ?",
                    (experiment_id,),
                ).fetchone()
                return int(row["cnt"]) if row is not None else 0
            finally:
                if close_after:
                    conn.close()

    def save_run(
        self,
        *,
        experiment_id: str,
        analysis_status: str,
        verdict: str | None,
        reliability: str,
        request_data: dict[str, Any],
        analysis_data: dict[str, Any],
        report_json_data: dict[str, Any],
        report_html: str,
        report_filename_json: str,
        report_filename_html: str,
    ) -> SavedRun:
        run_id = uuid4().hex
        created_at = (
            datetime.now(timezone.utc)
            .isoformat(timespec="seconds")
            .replace("+00:00", "Z")
        )
        with self._lock:
            conn, close_after = self._connect()
            try:
                row = conn.execute(
                    "SELECT COUNT(*) AS cnt FROM analyses WHERE experiment_id = ?",
                    (experiment_id,),
                ).fetchone()
                look_number = (int(row["cnt"]) if row is not None else 0) + 1
                conn.execute(
                    """
                    INSERT INTO analyses (
                        run_id, experiment_id, created_at, look_number,
                        analysis_status, verdict, reliability,
                        request_json, analysis_json, report_json, report_html,
                        report_filename_json, report_filename_html
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        run_id,
                        experiment_id,
                        created_at,
                        look_number,
                        analysis_status,
                        verdict,
                        reliability,
                        json.dumps(request_data),
                        json.dumps(analysis_data),
                        json.dumps(report_json_data),
                        report_html,
                        report_filename_json,
                        report_filename_html,
                    ),
                )
                conn.commit()
            finally:
                if close_after:
                    conn.close()
        return SavedRun(
            run_id=run_id,
            experiment_id=experiment_id,
            created_at=created_at,
            look_number=look_number,
            analysis_status=analysis_status,
            verdict=verdict,
            reliability=reliability,
            report_filename_json=report_filename_json,
            report_filename_html=report_filename_html,
        )

    def list_runs(
        self,
        *,
        limit: int = 50,
        experiment_id: str | None = None,
    ) -> list[dict[str, Any]]:
        safe_limit = max(1, min(limit, 200))
        with self._lock:
            conn, close_after = self._connect()
            try:
                if experiment_id:
                    rows = conn.execute(
                        """
                        SELECT run_id, experiment_id, created_at, look_number,
                               analysis_status, verdict, reliability
                        FROM analyses
                        WHERE experiment_id = ?
                        ORDER BY created_at DESC, rowid DESC
                        LIMIT ?
                        """,
                        (experiment_id, safe_limit),
                    ).fetchall()
                else:
                    rows = conn.execute(
                        """
                        SELECT run_id, experiment_id, created_at, look_number,
                               analysis_status, verdict, reliability
                        FROM analyses
                        ORDER BY created_at DESC, rowid DESC
                        LIMIT ?
                        """,
                        (safe_limit,),
                    ).fetchall()
                return [dict(row) for row in rows]
            finally:
                if close_after:
                    conn.close()

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        with self._lock:
            conn, close_after = self._connect()
            try:
                row = conn.execute(
                    """
                    SELECT run_id, experiment_id, created_at, look_number,
                           analysis_status, verdict, reliability,
                           request_json, analysis_json,
                           report_filename_json, report_filename_html
                    FROM analyses
                    WHERE run_id = ?
                    """,
                    (run_id,),
                ).fetchone()
                if row is None:
                    return None
                return {
                    "run_id": row["run_id"],
                    "experiment_id": row["experiment_id"],
                    "created_at": row["created_at"],
                    "look_number": row["look_number"],
                    "analysis_status": row["analysis_status"],
                    "verdict": row["verdict"],
                    "reliability": row["reliability"],
                    "request": json.loads(row["request_json"]),
                    "analysis": json.loads(row["analysis_json"]),
                    "report_filename_json": row["report_filename_json"],
                    "report_filename_html": row["report_filename_html"],
                }
            finally:
                if close_after:
                    conn.close()

    def get_report(self, run_id: str, fmt: str) -> tuple[str, str] | None:
        if fmt not in {"json", "html"}:
            return None
        col = "report_json" if fmt == "json" else "report_html"
        name_col = "report_filename_json" if fmt == "json" else "report_filename_html"
        with self._lock:
            conn, close_after = self._connect()
            try:
                row = conn.execute(
                    f"SELECT {col} AS content, {name_col} AS filename FROM analyses WHERE run_id = ?",
                    (run_id,),
                ).fetchone()
                if row is None:
                    return None
                return str(row["content"]), str(row["filename"])
            finally:
                if close_after:
                    conn.close()

    def delete_run(self, run_id: str) -> bool:
        with self._lock:
            conn, close_after = self._connect()
            try:
                cursor = conn.execute("DELETE FROM analyses WHERE run_id = ?", (run_id,))
                conn.commit()
                return cursor.rowcount > 0
            finally:
                if close_after:
                    conn.close()
