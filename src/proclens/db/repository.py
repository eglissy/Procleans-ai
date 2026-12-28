"""Database initialization, CSV ingestion pipeline, and safe query helpers."""

from __future__ import annotations

import csv
import sqlite3
from collections import defaultdict
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

from proclens.config import (
    DEFAULT_DB_PATH,
    SLA_BREACH_PENALTY_EUR,
    SLA_TARGETS_HOURS,
)

SCHEMA_FILE = Path(__file__).with_name("schema.sql")
TERMINAL_ACTIVITIES = {"Loan Disbursed", "Application Rejected"}


@contextmanager
def get_connection(db_path: Path = DEFAULT_DB_PATH) -> Iterator[sqlite3.Connection]:
    """Open a SQLite connection and guarantee it is closed cleanly on exit."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_database(db_path: Path = DEFAULT_DB_PATH) -> None:
    """Create tables, indexes, and analytical SQL views from schema.sql."""
    schema_sql = SCHEMA_FILE.read_text(encoding="utf-8")
    with get_connection(db_path) as conn:
        conn.executescript(schema_sql)


def ingest_event_log_csv(
    csv_path: Path,
    db_path: Path = DEFAULT_DB_PATH,
    process_name: str = "Loan Approval",
    process_description: str = "End-to-end banking loan origination and approval workflow",
    replace_existing: bool = True,
) -> dict[str, int]:
    """Ingest a process event-log CSV into the relational database.

    Groups raw events by case_id to compute case-level metrics (cycle time,
    status, outcome, SLA breach, rework count, total financial cost) and inserts
    everything atomically inside a single transaction.
    """
    init_database(db_path)

    events_by_case: dict[str, list[dict[str, str]]] = defaultdict(list)
    with csv_path.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            events_by_case[row["case_id"]].append(row)

    with get_connection(db_path) as conn:
        cur = conn.cursor()

        if replace_existing:
            cur.execute("DELETE FROM processes WHERE name = ?", (process_name,))

        cur.execute(
            "INSERT INTO processes (name, description) VALUES (?, ?)",
            (process_name, process_description),
        )
        process_id = cur.lastrowid

        cases_to_insert: list[tuple[Any, ...]] = []
        events_to_insert: list[tuple[Any, ...]] = []

        for case_id, case_events in events_by_case.items():
            # Ensure chronological order
            case_events.sort(key=lambda r: r["timestamp"])
            first = case_events[0]
            last = case_events[-1]

            loan_type = first["loan_type"]
            sla_target = SLA_TARGETS_HOURS.get(loan_type, 96.0)

            started_dt = datetime.strptime(first["timestamp"], "%Y-%m-%d %H:%M:%S")
            last_dt = datetime.strptime(last["timestamp"], "%Y-%m-%d %H:%M:%S")

            last_activity = last["activity"]
            if last_activity == "Loan Disbursed":
                status = "COMPLETED"
                outcome = "APPROVED"
                completed_at: str | None = last["timestamp"]
                cycle_time_hours: float | None = round(
                    (last_dt - started_dt).total_seconds() / 3600.0, 2
                )
                sla_breached = 1 if cycle_time_hours > sla_target else 0
            elif last_activity == "Application Rejected":
                status = "COMPLETED"
                outcome = "REJECTED"
                completed_at = last["timestamp"]
                cycle_time_hours = round(
                    (last_dt - started_dt).total_seconds() / 3600.0, 2
                )
                sla_breached = 1 if cycle_time_hours > sla_target else 0
            else:
                status = "IN_PROGRESS"
                outcome = "OPEN"
                completed_at = None
                cycle_time_hours = None
                sla_breached = 0

            rework_count = sum(1 for e in case_events if int(e["is_rework"]) == 1)
            activity_cost_sum = sum(float(e["event_cost_eur"]) for e in case_events)
            total_cost = round(
                activity_cost_sum + (SLA_BREACH_PENALTY_EUR if sla_breached else 0.0),
                2,
            )

            cases_to_insert.append(
                (
                    case_id,
                    process_id,
                    loan_type,
                    float(first["loan_amount_eur"]),
                    first["channel"],
                    first["branch"],
                    first["customer_segment"],
                    sla_target,
                    status,
                    outcome,
                    first["timestamp"],
                    completed_at,
                    cycle_time_hours,
                    sla_breached,
                    rework_count,
                    total_cost,
                )
            )

            for e in case_events:
                events_to_insert.append(
                    (
                        case_id,
                        e["activity"],
                        e["department"],
                        e["resource"],
                        e["timestamp"],
                        int(e["duration_minutes"]),
                        float(e["event_cost_eur"]),
                        int(e["is_rework"]),
                    )
                )

        cur.executemany(
            """
            INSERT INTO cases (
                case_id, process_id, loan_type, loan_amount_eur, channel, branch,
                customer_segment, sla_target_hours, status, outcome, started_at,
                completed_at, cycle_time_hours, sla_breached, rework_count,
                estimated_cost_eur
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            cases_to_insert,
        )

        cur.executemany(
            """
            INSERT INTO events (
                case_id, activity, department, resource, timestamp,
                duration_minutes, event_cost_eur, is_rework
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            events_to_insert,
        )

        conn.commit()

    return {
        "cases_ingested": len(cases_to_insert),
        "events_ingested": len(events_to_insert),
    }


def run_query(
    sql: str,
    params: tuple[Any, ...] = (),
    db_path: Path = DEFAULT_DB_PATH,
) -> list[dict[str, Any]]:
    """Execute a read query and return rows as plain Python dictionaries."""
    with get_connection(db_path) as conn:
        rows = conn.execute(sql, params).fetchall()
        return [dict(row) for row in rows]
