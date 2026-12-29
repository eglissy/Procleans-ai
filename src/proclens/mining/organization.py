"""Organizational Mining: Resource Workload, Handover-of-Work & Rework Attribution.

Implements standard Organizational Process Mining analyses over event logs:
  - Per-resource throughput, active processing minutes, rework rate & cost.
  - Department-to-department & resource-to-resource Handover-of-Work matrix
    capturing where inter-team handoff delays accumulate.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from pathlib import Path

import numpy as np
from pydantic import BaseModel

from proclens.config import DEFAULT_DB_PATH
from proclens.db.repository import run_query


class ResourceMetrics(BaseModel):
    resource: str
    department: str
    events_handled: int
    distinct_cases: int
    rework_events: int
    rework_share_pct: float
    avg_duration_minutes: float
    total_cost_eur: float


class HandoverEdge(BaseModel):
    from_department: str
    to_department: str
    handover_count: int
    avg_handoff_hours: float
    p90_handoff_hours: float


class OrganizationalMiningReport(BaseModel):
    total_resources: int
    total_departments: int
    resources: list[ResourceMetrics]
    department_handovers: list[HandoverEdge]


def analyze_organization(db_path: Path = DEFAULT_DB_PATH) -> OrganizationalMiningReport:
    """Compute per-resource workload metrics and inter-department handoff delays."""
    res_rows = run_query(
        """
        SELECT
            resource,
            department,
            COUNT(*) AS events_handled,
            COUNT(DISTINCT case_id) AS distinct_cases,
            SUM(is_rework) AS rework_events,
            ROUND(100.0 * SUM(is_rework) / COUNT(*), 1) AS rework_share_pct,
            ROUND(AVG(duration_minutes), 1) AS avg_duration_minutes,
            ROUND(SUM(event_cost_eur), 2) AS total_cost_eur
        FROM events
        GROUP BY resource, department
        ORDER BY events_handled DESC
        """,
        db_path=db_path,
    )

    resources = [ResourceMetrics(**r) for r in res_rows]
    departments = {r.department for r in resources}

    # Build inter-department Handover-of-Work timing distributions
    ev_rows = run_query(
        """
        SELECT case_id, department, timestamp
        FROM events
        ORDER BY case_id, timestamp, event_id
        """,
        db_path=db_path,
    )

    traces: dict[str, list[dict]] = defaultdict(list)
    for row in ev_rows:
        traces[row["case_id"]].append(row)

    handover_waits: dict[tuple[str, str], list[float]] = defaultdict(list)
    for trace in traces.values():
        times = [datetime.strptime(e["timestamp"], "%Y-%m-%d %H:%M:%S") for e in trace]
        for idx in range(len(trace) - 1):
            d_from = trace[idx]["department"]
            d_to = trace[idx + 1]["department"]
            if d_from == d_to:
                continue
            wait_h = max(0.0, (times[idx + 1] - times[idx]).total_seconds() / 3600.0)
            handover_waits[(d_from, d_to)].append(wait_h)

    handovers: list[HandoverEdge] = []
    for (d_from, d_to), waits in handover_waits.items():
        if len(waits) < 10:
            continue
        arr = np.asarray(waits, dtype=float)
        handovers.append(
            HandoverEdge(
                from_department=d_from,
                to_department=d_to,
                handover_count=len(waits),
                avg_handoff_hours=round(float(np.mean(arr)), 2),
                p90_handoff_hours=round(float(np.percentile(arr, 90)), 2),
            )
        )

    handovers.sort(key=lambda h: h.p90_handoff_hours, reverse=True)

    return OrganizationalMiningReport(
        total_resources=len(resources),
        total_departments=len(departments),
        resources=resources,
        department_handovers=handovers,
    )
