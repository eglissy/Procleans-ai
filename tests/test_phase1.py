"""Automated unit & integration tests for ProcLens AI — Phase 1."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from proclens.analytics.kpi_queries import (
    get_bottleneck_transitions,
    get_compliance_violations,
    get_executive_summary,
    get_kpis_by_loan_type,
    get_rework_by_channel,
)
from proclens.data.generator import generate_loan_event_log
from proclens.db.repository import ingest_event_log_csv


class TestPhase1Pipeline(unittest.TestCase):
    """Verify event-log generation, DB ingestion, and SQL KPI analytics."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)
        self.csv_path = self.tmp_dir / "test_events.csv"
        self.db_path = self.tmp_dir / "test_proclens.db"

        generate_loan_event_log(
            output_csv=self.csv_path,
            num_completed_cases=300,
            num_open_cases=25,
            seed=42,
        )
        self.stats = ingest_event_log_csv(
            csv_path=self.csv_path,
            db_path=self.db_path,
        )

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_ingestion_counts_match_generated_cases(self) -> None:
        self.assertEqual(self.stats["cases_ingested"], 325)
        self.assertGreater(self.stats["events_ingested"], 1500)

    def test_executive_summary_metrics(self) -> None:
        summary = get_executive_summary(db_path=self.db_path)
        self.assertEqual(summary["total_cases"], 325)
        self.assertEqual(summary["completed_cases"], 300)
        self.assertEqual(summary["open_cases"], 25)
        self.assertGreater(summary["avg_cycle_time_hours"], 20.0)
        self.assertGreater(summary["total_estimated_cost_eur"], 0.0)

    def test_loan_type_breakdown_has_all_four_types(self) -> None:
        rows = get_kpis_by_loan_type(db_path=self.db_path)
        loan_types = {r["loan_type"] for r in rows}
        self.assertEqual(loan_types, {"Personal", "Auto", "SME Business", "Mortgage"})

    def test_bottleneck_transitions_detect_major_waits(self) -> None:
        bottlenecks = get_bottleneck_transitions(limit=5, db_path=self.db_path)
        self.assertGreater(len(bottlenecks), 0)
        # Verify sorted descending by avg_wait_hours
        waits = [b["avg_wait_hours"] for b in bottlenecks]
        self.assertEqual(waits, sorted(waits, reverse=True))
        top_pairs = {(b["from_activity"], b["to_activity"]) for b in bottlenecks[:3]}
        self.assertTrue(
            ("Credit Score Check", "Risk Assessment") in top_pairs
            or ("Request Missing Documents", "Documents Verified") in top_pairs
        )

    def test_rework_is_higher_in_branch_and_partner_than_online(self) -> None:
        rows = {r["channel"]: r for r in get_rework_by_channel(db_path=self.db_path)}
        self.assertGreater(rows["Partner"]["rework_rate_pct"], rows["Online"]["rework_rate_pct"])
        self.assertGreater(rows["Branch"]["rework_rate_pct"], rows["Online"]["rework_rate_pct"])

    def test_compliance_violations_only_return_high_value_loans(self) -> None:
        violations = get_compliance_violations(threshold_eur=25_000.0, db_path=self.db_path)
        self.assertGreater(len(violations), 0)
        for v in violations:
            self.assertGreaterEqual(v["loan_amount_eur"], 25_000.0)


if __name__ == "__main__":
    unittest.main()
