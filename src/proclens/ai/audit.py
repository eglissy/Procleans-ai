"""Persistent Enterprise AI Audit & Observability Logging."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from proclens.ai.models import CopilotResponse
from proclens.config import DEFAULT_DB_PATH
from proclens.db.repository import get_connection, run_query

AUDIT_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS ai_audit_logs (
    audit_id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    request_id               TEXT NOT NULL UNIQUE,
    created_at               TEXT NOT NULL DEFAULT (datetime('now')),
    question                 TEXT NOT NULL,
    detected_language        TEXT NOT NULL,
    intent                   TEXT NOT NULL,
    provider_used            TEXT NOT NULL,
    grounded                 INTEGER NOT NULL CHECK (grounded IN (0, 1)),
    blocked_security_attempt INTEGER NOT NULL DEFAULT 0 CHECK (blocked_security_attempt IN (0, 1)),
    sql_queries_json         TEXT NOT NULL DEFAULT '[]',
    tools_called_json        TEXT NOT NULL DEFAULT '[]',
    total_latency_ms         REAL NOT NULL DEFAULT 0.0
);
CREATE INDEX IF NOT EXISTS idx_audit_created_at ON ai_audit_logs(created_at DESC);
"""


def init_audit_table(db_path: Path = DEFAULT_DB_PATH) -> None:
    """Ensure the `ai_audit_logs` observability table exists."""
    with get_connection(db_path) as conn:
        conn.executescript(AUDIT_SCHEMA_SQL)


def log_copilot_interaction(
    response: CopilotResponse,
    db_path: Path = DEFAULT_DB_PATH,
) -> None:
    """Persist a Copilot response trace to `ai_audit_logs`."""
    init_audit_table(db_path)
    tools_called = [t.tool_name for t in response.tool_traces]

    with get_connection(db_path) as conn:
        conn.execute(
            """
            INSERT INTO ai_audit_logs (
                request_id, question, detected_language, intent, provider_used,
                grounded, blocked_security_attempt, sql_queries_json,
                tools_called_json, total_latency_ms
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                response.request_id,
                response.question,
                response.detected_language,
                response.intent,
                response.provider_used,
                1 if response.grounded else 0,
                1 if response.blocked_security_attempt else 0,
                json.dumps(response.sql_queries_executed),
                json.dumps(tools_called),
                round(response.total_latency_ms, 2),
            ),
        )


def get_recent_audit_logs(
    limit: int = 20,
    db_path: Path = DEFAULT_DB_PATH,
) -> list[dict[str, Any]]:
    """Retrieve the latest AI Copilot audit log entries."""
    init_audit_table(db_path)
    return run_query(
        """
        SELECT
            request_id,
            created_at,
            question,
            detected_language,
            intent,
            provider_used,
            grounded,
            blocked_security_attempt,
            sql_queries_json,
            tools_called_json,
            total_latency_ms
        FROM ai_audit_logs
        ORDER BY audit_id DESC
        LIMIT ?
        """,
        params=(limit,),
        db_path=db_path,
    )
