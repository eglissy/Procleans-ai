"""Case Explorer & Individual Event-Trace Timeline Service."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from proclens.config import DEFAULT_DB_PATH
from proclens.db.repository import run_query
from proclens.mining.conformance import run_conformance_check
from proclens.ml.predictor import predict_open_cases_risk
from proclens.ml.trainer import DEFAULT_MODEL_PATH


def list_cases(
    db_path: Path = DEFAULT_DB_PATH,
    branch: str | None = None,
    loan_type: str | None = None,
    channel: str | None = None,
    status: str | None = None,
    search: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    """Return filtered, paginated loan cases plus filter facet options."""
    clauses: list[str] = []
    params: list[Any] = []

    if branch and branch != "ALL":
        clauses.append("branch = ?")
        params.append(branch)
    if loan_type and loan_type != "ALL":
        clauses.append("loan_type = ?")
        params.append(loan_type)
    if channel and channel != "ALL":
        clauses.append("channel = ?")
        params.append(channel)
    if status and status != "ALL":
        clauses.append("status = ?")
        params.append(status)
    if search:
        clauses.append("case_id LIKE ?")
        params.append(f"%{search.strip()}%")

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""

    total_row = run_query(
        f"SELECT COUNT(*) AS cnt FROM cases {where_sql}",
        params=tuple(params),
        db_path=db_path,
    )[0]

    rows = run_query(
        f"""
        SELECT
            case_id, loan_type, loan_amount_eur, channel, branch,
            customer_segment, sla_target_hours, status, outcome,
            started_at, completed_at, cycle_time_hours,
            sla_breached, rework_count, estimated_cost_eur
        FROM cases
        {where_sql}
        ORDER BY started_at DESC
        LIMIT ? OFFSET ?
        """,
        params=tuple([*params, limit, offset]),
        db_path=db_path,
    )

    return {
        "total": int(total_row["cnt"]),
        "limit": limit,
        "offset": offset,
        "cases": rows,
    }


def get_case_timeline(
    case_id: str,
    db_path: Path = DEFAULT_DB_PATH,
    model_path: Path = DEFAULT_MODEL_PATH,
) -> dict[str, Any] | None:
    """Return full case metadata, chronological event timeline, violations & ML score."""
    case_rows = run_query(
        "SELECT * FROM cases WHERE case_id = ?",
        params=(case_id,),
        db_path=db_path,
    )
    if not case_rows:
        return None
    case = case_rows[0]

    events = run_query(
        """
        SELECT
            event_id, activity, department, resource,
            timestamp, duration_minutes, event_cost_eur, is_rework
        FROM events
        WHERE case_id = ?
        ORDER BY timestamp, event_id
        """,
        params=(case_id,),
        db_path=db_path,
    )

    timeline: list[dict[str, Any]] = []
    prev_dt: datetime | None = None
    for idx, ev in enumerate(events, start=1):
        curr_dt = datetime.strptime(ev["timestamp"], "%Y-%m-%d %H:%M:%S")
        wait_hours = (
            round(max(0.0, (curr_dt - prev_dt).total_seconds() / 3600.0), 2)
            if prev_dt is not None
            else 0.0
        )
        prev_dt = curr_dt
        timeline.append(
            {
                "step": idx,
                **ev,
                "wait_from_prev_hours": wait_hours,
            }
        )

    # Attach any compliance violations for this case
    conf = run_conformance_check(db_path=db_path)
    case_violations = [v.model_dump() for v in conf.violations if v.case_id == case_id]

    # Attach live ML SLA breach risk if open
    ml_risk = None
    if case["status"] == "IN_PROGRESS":
        preds = predict_open_cases_risk(db_path=db_path, model_path=model_path)
        for p in preds:
            if p.case_id == case_id:
                ml_risk = p.model_dump()
                break

    return {
        "case": case,
        "timeline": timeline,
        "violations": case_violations,
        "ml_risk": ml_risk,
    }
