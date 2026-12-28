"""End-to-end Phase 1 Demo: Generate -> Ingest -> SQL Executive Report."""

from __future__ import annotations

import sys
from pathlib import Path

# Allow running directly with `python scripts/run_phase1_demo.py`
PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from proclens.analytics.kpi_queries import (
    get_bottleneck_transitions,
    get_compliance_violations,
    get_executive_summary,
    get_kpis_by_loan_type,
    get_rework_by_channel,
)
from proclens.config import DEFAULT_DB_PATH, DEFAULT_EVENT_LOG_CSV
from proclens.data.generator import generate_loan_event_log
from proclens.db.repository import ingest_event_log_csv


def _print_table(title: str, rows: list[dict]) -> None:
    print(f"\n{'=' * 78}")
    print(f" {title}")
    print(f"{'=' * 78}")
    if not rows:
        print(" (No rows)")
        return
    headers = list(rows[0].keys())
    widths = {
        h: max(len(str(h)), *(len(str(r[h])) for r in rows))
        for h in headers
    }
    header_line = " | ".join(str(h).ljust(widths[h]) for h in headers)
    print(header_line)
    print("-" * len(header_line))
    for r in rows:
        print(" | ".join(str(r[h]).ljust(widths[h]) for h in headers))


def main() -> None:
    print("[1/3] Generating realistic Loan Approval event log...")
    csv_path = generate_loan_event_log(output_csv=DEFAULT_EVENT_LOG_CSV)
    print(f"      Saved CSV -> {csv_path}")

    print("[2/3] Ingesting event log into relational SQLite database...")
    stats = ingest_event_log_csv(csv_path=csv_path, db_path=DEFAULT_DB_PATH)
    print(
        f"      Loaded {stats['cases_ingested']} cases and "
        f"{stats['events_ingested']} events -> {DEFAULT_DB_PATH}"
    )

    print("[3/3] Running SQL KPI Analytics...")
    summary = get_executive_summary()
    _print_table("EXECUTIVE SUMMARY", [summary])
    _print_table("KPIs BY LOAN TYPE", get_kpis_by_loan_type())
    _print_table("TOP PROCESS BOTTLENECKS (SQL LEAD() Window View)", get_bottleneck_transitions(limit=6))
    _print_table("DOCUMENT REWORK BY SUBMISSION CHANNEL", get_rework_by_channel())

    violations = get_compliance_violations()
    _print_table(
        f"COMPLIANCE RED FLAGS: Loans >= 25,000 EUR Signed WITHOUT Manager Approval ({len(violations)} found)",
        violations[:10],
    )


if __name__ == "__main__":
    main()
