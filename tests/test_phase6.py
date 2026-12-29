"""Automated tests for ProcLens AI — Phase 6 (IEEE XES Benchmark & Production Ops)."""

from __future__ import annotations

import csv
import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from proclens.db.repository import ingest_event_log_csv
from proclens.mining import discover_dfg, parse_xes_file


class TestPhase6ProductionAndBenchmark(unittest.TestCase):
    """Verify BPI Challenge IEEE XES end-to-end pipeline and DevOps artifacts."""

    def test_bpi_challenge_xes_end_to_end_ingestion_and_dfg(self) -> None:
        xes_path = PROJECT_ROOT / "data" / "samples" / "bpi_challenge_sample.xes"
        self.assertTrue(xes_path.exists())

        events = parse_xes_file(xes_path)
        self.assertEqual(len(events), 21)

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            csv_path = tmp_dir / "bpi.csv"
            db_path = tmp_dir / "bpi.db"

            with csv_path.open("w", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, fieldnames=list(events[0].keys()))
                writer.writeheader()
                writer.writerows(events)

            stats = ingest_event_log_csv(
                csv_path=csv_path,
                db_path=db_path,
                process_name="BPI Sample",
            )
            self.assertEqual(stats["cases_ingested"], 4)
            self.assertEqual(stats["events_ingested"], 21)

            dfg = discover_dfg(db_path=db_path, min_edge_frequency=1)
            self.assertEqual(dfg.total_cases, 4)
            self.assertGreater(len(dfg.bottleneck_edges), 0)

    def test_production_devops_and_postgres_artifacts_exist(self) -> None:
        dockerfile = (PROJECT_ROOT / "Dockerfile").read_text(encoding="utf-8")
        self.assertIn("USER appuser", dockerfile)
        self.assertIn("HEALTHCHECK", dockerfile)
        self.assertIn("uvicorn", dockerfile)

        compose = (PROJECT_ROOT / "docker-compose.yml").read_text(encoding="utf-8")
        self.assertIn("postgres:16-alpine", compose)
        self.assertIn("proclens-api", compose)

        pg_schema = (
            PROJECT_ROOT / "src" / "proclens" / "db" / "postgres_schema.sql"
        ).read_text(encoding="utf-8")
        self.assertIn("LEAD(e.activity)", pg_schema)
        self.assertIn("ai_audit_logs", pg_schema)

        ci_yml = (PROJECT_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        self.assertIn("unittest discover", ci_yml)
        self.assertIn("security_block_rate_pct", ci_yml)


if __name__ == "__main__":
    unittest.main()
