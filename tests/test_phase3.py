"""Automated tests for ProcLens AI — Phase 3 (ML SLA Breach Risk Predictor)."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from proclens.data.generator import generate_loan_event_log
from proclens.db.repository import ingest_event_log_csv
from proclens.ml import predict_open_cases_risk, train_and_evaluate_sla_model
from proclens.ml.features import build_open_cases_dataset, build_training_dataset


class TestPhase3MLPipeline(unittest.TestCase):
    """Verify leak-free prefix features, model benchmarking, and live risk scoring."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)
        self.csv_path = self.tmp_dir / "phase3_events.csv"
        self.db_path = self.tmp_dir / "phase3_proclens.db"
        self.model_path = self.tmp_dir / "sla_model.joblib"
        self.metrics_path = self.tmp_dir / "sla_metrics.json"

        generate_loan_event_log(
            output_csv=self.csv_path,
            num_completed_cases=400,
            num_open_cases=40,
            seed=42,
        )
        ingest_event_log_csv(csv_path=self.csv_path, db_path=self.db_path)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_prefix_feature_extraction_is_leak_free(self) -> None:
        df_train = build_training_dataset(db_path=self.db_path)
        df_open = build_open_cases_dataset(db_path=self.db_path)

        # No completed-only leakage columns may exist
        self.assertNotIn("cycle_time_hours", df_train.columns)
        self.assertNotIn("completed_at", df_train.columns)
        self.assertGreater(len(df_train), 400)
        self.assertEqual(len(df_open), 40)
        self.assertTrue((df_train["elapsed_hours"] >= 0).all())

    def test_train_benchmarks_three_models_and_achieves_strong_auc(self) -> None:
        report = train_and_evaluate_sla_model(
            db_path=self.db_path,
            model_output_path=self.model_path,
            metrics_output_path=self.metrics_path,
        )
        self.assertEqual(len(report.benchmarks), 3)
        self.assertTrue(self.model_path.exists())
        self.assertTrue(self.metrics_path.exists())
        # Champion model should beat random guessing by a wide margin
        self.assertGreater(report.benchmarks[0].roc_auc, 0.75)
        self.assertGreater(len(report.top_features), 0)

    def test_live_scorer_ranks_open_cases_with_explanations(self) -> None:
        train_and_evaluate_sla_model(
            db_path=self.db_path,
            model_output_path=self.model_path,
            metrics_output_path=self.metrics_path,
        )
        preds = predict_open_cases_risk(
            db_path=self.db_path,
            model_path=self.model_path,
        )
        self.assertEqual(len(preds), 40)
        probs = [p.breach_probability for p in preds]
        self.assertEqual(probs, sorted(probs, reverse=True))
        for p in preds:
            self.assertIn(p.risk_level, {"CRITICAL", "HIGH", "MEDIUM", "LOW"})
            self.assertGreater(len(p.risk_reasons), 0)
            self.assertTrue(len(p.recommended_action) > 0)


if __name__ == "__main__":
    unittest.main()
