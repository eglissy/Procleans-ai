"""Trace Variant Analysis: Discover standard Happy Paths vs Process Deviations."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path

from proclens.config import DEFAULT_DB_PATH
from proclens.db.repository import run_query
from proclens.mining.models import ProcessVariant

# Canonical ideal happy-path sequences (approved without rework or violations)
HAPPY_PATH_SEQUENCES: set[tuple[str, ...]] = {
    (
        "Application Submitted",
        "Documents Verified",
        "Credit Score Check",
        "Risk Assessment",
        "Contract Signed",
        "Loan Disbursed",
    ),
    (
        "Application Submitted",
        "Documents Verified",
        "Credit Score Check",
        "Risk Assessment",
        "Manager Approval",
        "Contract Signed",
        "Loan Disbursed",
    ),
}


def analyze_variants(
    db_path: Path = DEFAULT_DB_PATH,
    top_n: int = 10,
) -> list[ProcessVariant]:
    """Group completed cases by exact activity trace and compute performance KPIs."""
    rows = run_query(
        """
        SELECT
            c.case_id,
            c.cycle_time_hours,
            c.sla_breached,
            c.estimated_cost_eur,
            c.rework_count,
            e.activity
        FROM cases c
        JOIN events e ON e.case_id = c.case_id
        WHERE c.status = 'COMPLETED'
        ORDER BY c.case_id, e.timestamp, e.event_id
        """,
        db_path=db_path,
    )

    case_traces: dict[str, list[str]] = defaultdict(list)
    case_meta: dict[str, dict] = {}

    for r in rows:
        cid = r["case_id"]
        case_traces[cid].append(r["activity"])
        if cid not in case_meta:
            case_meta[cid] = {
                "cycle_time_hours": float(r["cycle_time_hours"] or 0.0),
                "sla_breached": int(r["sla_breached"]),
                "estimated_cost_eur": float(r["estimated_cost_eur"]),
                "rework_count": int(r["rework_count"]),
            }

    total_completed = len(case_traces)
    if total_completed == 0:
        return []

    grouped: dict[tuple[str, ...], list[str]] = defaultdict(list)
    for cid, trace in case_traces.items():
        grouped[tuple(trace)].append(cid)

    sorted_groups = sorted(grouped.items(), key=lambda kv: len(kv[1]), reverse=True)

    variants: list[ProcessVariant] = []
    for idx, (seq, cids) in enumerate(sorted_groups[:top_n], start=1):
        count = len(cids)
        avg_cycle = sum(case_meta[c]["cycle_time_hours"] for c in cids) / count
        sla_breach_pct = 100.0 * sum(case_meta[c]["sla_breached"] for c in cids) / count
        avg_cost = sum(case_meta[c]["estimated_cost_eur"] for c in cids) / count
        has_rework = any(case_meta[c]["rework_count"] > 0 for c in cids)

        variants.append(
            ProcessVariant(
                variant_id=f"VAR-{idx:02d}",
                activities=list(seq),
                case_count=count,
                share_pct=round(100.0 * count / total_completed, 1),
                avg_cycle_time_hours=round(avg_cycle, 1),
                sla_breach_rate_pct=round(sla_breach_pct, 1),
                avg_cost_eur=round(avg_cost, 2),
                has_rework=has_rework,
                is_happy_path=seq in HAPPY_PATH_SEQUENCES,
            )
        )

    return variants
