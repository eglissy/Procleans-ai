"""Leak-Free Prefix Feature Engineering for Predictive Process Monitoring.

In real Process Mining ML, training on final case attributes like
`cycle_time_hours` causes severe data leakage because an in-flight case has
not finished yet.

Instead, this module extracts **prefix snapshots** at realistic mid-process
checkpoints (e.g., after `Documents Verified`, `Credit Score Check`, or
`Risk Assessment`), using ONLY information available up to that timestamp.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from pathlib import Path

import pandas as pd

from proclens.config import DEFAULT_DB_PATH
from proclens.db.repository import run_query

CATEGORICAL_FEATURES: list[str] = [
    "loan_type",
    "channel",
    "branch",
    "customer_segment",
    "current_activity",
]

NUMERIC_FEATURES: list[str] = [
    "loan_amount_eur",
    "sla_target_hours",
    "requires_manager_approval",
    "events_so_far",
    "elapsed_hours",
    "elapsed_to_sla_ratio",
    "rework_events_so_far",
    "has_rework_so_far",
    "max_wait_so_far_hours",
    "start_day_of_week",
    "start_hour",
]

ALL_MODEL_FEATURES: list[str] = CATEGORICAL_FEATURES + NUMERIC_FEATURES

# Checkpoints where in-flight loans are realistically scored before completion
CHECKPOINT_ACTIVITIES = {"Documents Verified", "Credit Score Check", "Risk Assessment"}


def _build_snapshot_row(case_meta: dict, prefix_events: list[dict]) -> dict[str, object]:
    """Compute leak-free features strictly from events observed in `prefix_events`."""
    parsed_times = [
        datetime.strptime(ev["timestamp"], "%Y-%m-%d %H:%M:%S")
        for ev in prefix_events
    ]
    start_dt = parsed_times[0]
    latest_dt = parsed_times[-1]

    elapsed_hours = max(0.0, (latest_dt - start_dt).total_seconds() / 3600.0)
    sla_target = float(case_meta["sla_target_hours"])
    elapsed_ratio = elapsed_hours / sla_target if sla_target > 0 else 0.0

    waits = [
        max(0.0, (parsed_times[i] - parsed_times[i - 1]).total_seconds() / 3600.0)
        for i in range(1, len(parsed_times))
    ]
    max_wait = max(waits) if waits else 0.0

    rework_events = sum(1 for ev in prefix_events if int(ev["is_rework"]) == 1)
    amount = float(case_meta["loan_amount_eur"])

    return {
        "case_id": case_meta["case_id"],
        "loan_type": case_meta["loan_type"],
        "channel": case_meta["channel"],
        "branch": case_meta["branch"],
        "customer_segment": case_meta["customer_segment"],
        "current_activity": prefix_events[-1]["activity"],
        "loan_amount_eur": amount,
        "sla_target_hours": sla_target,
        "requires_manager_approval": 1 if amount >= 25_000.0 else 0,
        "events_so_far": len(prefix_events),
        "elapsed_hours": round(elapsed_hours, 2),
        "elapsed_to_sla_ratio": round(elapsed_ratio, 4),
        "rework_events_so_far": rework_events,
        "has_rework_so_far": 1 if rework_events > 0 else 0,
        "max_wait_so_far_hours": round(max_wait, 2),
        "start_day_of_week": start_dt.weekday(),
        "start_hour": start_dt.hour,
        "sla_breached": int(case_meta["sla_breached"]),
    }


def _load_cases_and_traces(
    status: str,
    db_path: Path = DEFAULT_DB_PATH,
) -> tuple[dict[str, dict], dict[str, list[dict]]]:
    rows = run_query(
        """
        SELECT
            c.case_id,
            c.loan_type,
            c.loan_amount_eur,
            c.channel,
            c.branch,
            c.customer_segment,
            c.sla_target_hours,
            c.sla_breached,
            e.activity,
            e.timestamp,
            e.is_rework
        FROM cases c
        JOIN events e ON e.case_id = c.case_id
        WHERE c.status = ?
        ORDER BY c.case_id, e.timestamp, e.event_id
        """,
        params=(status,),
        db_path=db_path,
    )

    cases_meta: dict[str, dict] = {}
    traces: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        cid = r["case_id"]
        if cid not in cases_meta:
            cases_meta[cid] = dict(r)
        traces[cid].append(dict(r))

    return cases_meta, traces


def build_training_dataset(db_path: Path = DEFAULT_DB_PATH) -> pd.DataFrame:
    """Create a prefix-level training DataFrame from COMPLETED historical cases."""
    cases_meta, traces = _load_cases_and_traces(status="COMPLETED", db_path=db_path)

    snapshots: list[dict[str, object]] = []
    for cid, trace in traces.items():
        # Extract snapshots strictly before the final terminal activity
        for idx in range(1, len(trace) - 1):
            if trace[idx]["activity"] in CHECKPOINT_ACTIVITIES:
                snapshots.append(_build_snapshot_row(cases_meta[cid], trace[: idx + 1]))

    return pd.DataFrame(snapshots)


def build_open_cases_dataset(db_path: Path = DEFAULT_DB_PATH) -> pd.DataFrame:
    """Create a live inference DataFrame from currently IN_PROGRESS cases."""
    cases_meta, traces = _load_cases_and_traces(status="IN_PROGRESS", db_path=db_path)

    snapshots: list[dict[str, object]] = []
    for cid, trace in traces.items():
        snapshots.append(_build_snapshot_row(cases_meta[cid], trace))

    return pd.DataFrame(snapshots)
