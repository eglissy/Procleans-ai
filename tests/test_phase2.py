"""Automated tests for ProcLens AI — Phase 2 (Process Mining Engine)."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from proclens.data.generator import generate_loan_event_log
from proclens.db.repository import ingest_event_log_csv
from proclens.mining import (
    analyze_financial_impact,
    analyze_variants,
    discover_dfg,
    export_dfg_to_mermaid,
    parse_xes_file,
    run_conformance_check,
)


SAMPLE_XES = """<?xml version="1.0" encoding="UTF-8" ?>
<log xes.version="1.0" xmlns="http://www.xes-standard.org/">
  <trace>
    <string key="concept:name" value="XES-CASE-01"/>
    <float key="AMOUNT_REQ" value="32000.0"/>
    <event>
      <string key="concept:name" value="Application Submitted"/>
      <string key="org:resource" value="SYSTEM"/>
      <date key="time:timestamp" value="2026-02-01T09:00:00Z"/>
    </event>
    <event>
      <string key="concept:name" value="Risk Assessment"/>
      <string key="org:resource" value="RISK_01"/>
      <date key="time:timestamp" value="2026-02-02T11:30:00Z"/>
    </event>
  </trace>
</log>
"""


class TestPhase2ProcessMining(unittest.TestCase):
    """Verify DFG discovery, variants, conformance, financial ROI, and XES parsing."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)
        self.csv_path = self.tmp_dir / "phase2_events.csv"
        self.db_path = self.tmp_dir / "phase2_proclens.db"

        generate_loan_event_log(
            output_csv=self.csv_path,
            num_completed_cases=350,
            num_open_cases=30,
            seed=42,
        )
        ingest_event_log_csv(csv_path=self.csv_path, db_path=self.db_path)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_dfg_discovers_nodes_edges_and_bottlenecks(self) -> None:
        dfg = discover_dfg(db_path=self.db_path)
        self.assertEqual(dfg.total_cases, 380)
        self.assertGreaterEqual(len(dfg.nodes), 8)
        self.assertGreater(len(dfg.bottleneck_edges), 0)

        for edge in dfg.edges:
            self.assertLessEqual(edge.median_wait_hours, edge.max_wait_hours)
            self.assertLessEqual(edge.p90_wait_hours, edge.max_wait_hours)

        mermaid = export_dfg_to_mermaid(dfg, min_edge_frequency=5)
        self.assertTrue(mermaid.startswith("flowchart TD"))
        self.assertIn("linkStyle", mermaid)

    def test_variants_sum_and_identify_happy_paths(self) -> None:
        variants = analyze_variants(db_path=self.db_path, top_n=10)
        self.assertGreater(len(variants), 3)
        self.assertTrue(any(v.is_happy_path for v in variants))
        self.assertTrue(any(v.has_rework for v in variants))
        # Ensure sorted descending by case count
        counts = [v.case_count for v in variants]
        self.assertEqual(counts, sorted(counts, reverse=True))

    def test_conformance_detects_high_severity_manager_approval_violations(self) -> None:
        report = run_conformance_check(db_path=self.db_path)
        self.assertEqual(report.total_checked_cases, 350)
        self.assertEqual(
            report.conformant_cases + report.non_conformant_cases,
            report.total_checked_cases,
        )
        self.assertGreater(report.high_severity_exposure_eur, 0.0)
        self.assertIn("RULE_01: Mandatory Manager Approval", report.violations_by_rule)

    def test_financial_impact_calculates_waste_and_what_if_roi(self) -> None:
        fin = analyze_financial_impact(db_path=self.db_path)
        self.assertGreater(fin.total_process_cost_eur, 0.0)
        self.assertGreater(fin.avoidable_waste_eur, 0.0)
        self.assertEqual(len(fin.what_if_scenarios), 2)
        for scenario in fin.what_if_scenarios:
            self.assertGreater(scenario.period_savings_eur, 0.0)
            self.assertGreaterEqual(scenario.annualized_savings_eur, scenario.period_savings_eur)

    def test_xes_parser_imports_ieee_standard_xml(self) -> None:
        xes_file = self.tmp_dir / "sample.xes"
        xes_file.write_text(SAMPLE_XES, encoding="utf-8")
        events = parse_xes_file(xes_file)
        self.assertEqual(len(events), 2)
        self.assertEqual(events[0]["case_id"], "XES-CASE-01")
        self.assertEqual(events[0]["activity"], "Application Submitted")
        self.assertEqual(events[1]["activity"], "Risk Assessment")
        self.assertEqual(events[1]["loan_amount_eur"], 32000.0)


if __name__ == "__main__":
    unittest.main()
