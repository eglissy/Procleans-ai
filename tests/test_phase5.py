"""End-to-end HTTP integration tests for ProcLens AI — Phase 5 (FastAPI & Dashboard)."""

from __future__ import annotations

import socket
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

import requests
import uvicorn

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from proclens.api.app import create_app
from proclens.data.generator import generate_loan_event_log
from proclens.db.repository import ingest_event_log_csv
from proclens.ml import train_and_evaluate_sla_model


def _get_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class TestPhase5FastAPI(unittest.TestCase):
    """Spin up the real FastAPI app over HTTP and verify all core endpoints."""

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory()
        tmp_dir = Path(cls._tmp.name)
        cls.csv_path = tmp_dir / "api_events.csv"
        cls.db_path = tmp_dir / "api_proclens.db"
        cls.model_path = tmp_dir / "api_model.joblib"
        cls.metrics_path = tmp_dir / "api_metrics.json"
        cls.eval_path = tmp_dir / "api_eval.json"

        generate_loan_event_log(
            output_csv=cls.csv_path,
            num_completed_cases=300,
            num_open_cases=25,
            seed=42,
        )
        ingest_event_log_csv(csv_path=cls.csv_path, db_path=cls.db_path)
        train_and_evaluate_sla_model(
            db_path=cls.db_path,
            model_output_path=cls.model_path,
            metrics_output_path=cls.metrics_path,
        )

        cls.port = _get_free_port()
        cls.base_url = f"http://127.0.0.1:{cls.port}"

        test_app = create_app(
            db_path=cls.db_path,
            model_path=cls.model_path,
            metrics_path=cls.metrics_path,
            eval_report_path=cls.eval_path,
        )
        config = uvicorn.Config(test_app, host="127.0.0.1", port=cls.port, log_level="error")
        cls._server = uvicorn.Server(config)
        cls._thread = threading.Thread(target=cls._server.run, daemon=True)
        cls._thread.start()

        # Wait for server readiness
        for _ in range(50):
            try:
                r = requests.get(f"{cls.base_url}/api/health", timeout=0.5)
                if r.status_code == 200:
                    return
            except requests.RequestException:
                time.sleep(0.1)
        raise RuntimeError("FastAPI test server failed to start in time.")

    @classmethod
    def tearDownClass(cls) -> None:
        cls._server.should_exit = True
        cls._thread.join(timeout=3.0)
        cls._tmp.cleanup()

    def test_dashboard_html_and_static_assets_served(self) -> None:
        r_html = requests.get(f"{self.base_url}/", timeout=5)
        self.assertEqual(r_html.status_code, 200)
        self.assertIn("ProcLens", r_html.text)

        r_css = requests.get(f"{self.base_url}/static/styles.css", timeout=5)
        self.assertEqual(r_css.status_code, 200)

        r_js = requests.get(f"{self.base_url}/static/app.js", timeout=5)
        self.assertEqual(r_js.status_code, 200)

    def test_org_mining_simulator_and_case_timeline_endpoints(self) -> None:
        org = requests.get(f"{self.base_url}/api/mining/organization", timeout=5).json()
        self.assertGreater(org["total_resources"], 5)
        self.assertGreater(len(org["department_handovers"]), 0)

        sim = requests.post(
            f"{self.base_url}/api/mining/simulate",
            json={
                "rework_reduction_pct": 60.0,
                "risk_wait_reduction_pct": 40.0,
                "manager_threshold_eur": 35000.0,
            },
            timeout=10,
        ).json()
        self.assertLess(
            sim["simulated"]["avg_cycle_time_hours"],
            sim["baseline"]["avg_cycle_time_hours"],
        )
        self.assertGreater(sim["annualized_savings_eur"], 0.0)
        self.assertGreaterEqual(sim["sla_breaches_prevented"], 1)

        cases_res = requests.get(
            f"{self.base_url}/api/cases?branch=Tirana%20HQ&limit=10",
            timeout=5,
        ).json()
        self.assertGreater(cases_res["total"], 0)
        first_cid = cases_res["cases"][0]["case_id"]

        tl = requests.get(f"{self.base_url}/api/cases/{first_cid}", timeout=5).json()
        self.assertEqual(tl["case"]["case_id"], first_cid)
        self.assertGreaterEqual(len(tl["timeline"]), 2)

    def test_analytics_and_process_mining_endpoints(self) -> None:
        summary = requests.get(f"{self.base_url}/api/analytics/summary", timeout=5).json()
        self.assertEqual(summary["total_cases"], 325)

        dfg = requests.get(f"{self.base_url}/api/mining/dfg", timeout=5).json()
        self.assertIn("flowchart TD", dfg["mermaid_diagram"])
        self.assertGreater(len(dfg["bottleneck_edges"]), 0)

        conf = requests.get(f"{self.base_url}/api/mining/conformance", timeout=5).json()
        self.assertEqual(conf["total_checked_cases"], 300)

        roi = requests.get(f"{self.base_url}/api/mining/financial-roi", timeout=5).json()
        self.assertGreater(roi["avoidable_waste_eur"], 0)

    def test_ml_endpoints_return_benchmarks_and_open_risks(self) -> None:
        metrics = requests.get(f"{self.base_url}/api/ml/metrics", timeout=5).json()
        self.assertEqual(len(metrics["benchmarks"]), 3)

        open_risks = requests.get(f"{self.base_url}/api/ml/open-risks", timeout=5).json()
        self.assertEqual(open_risks["total_open_cases"], 25)
        self.assertEqual(len(open_risks["cases"]), 25)

    def test_bilingual_copilot_sql_guard_and_eval_endpoints(self) -> None:
        r_sq = requests.post(
            f"{self.base_url}/api/copilot/ask",
            json={"question": "Cili lloj kredie ka më shumë shkelje të SLA-së?"},
            timeout=10,
        )
        self.assertEqual(r_sq.status_code, 200)
        body_sq = r_sq.json()
        self.assertEqual(body_sq["detected_language"], "sq")
        self.assertTrue(body_sq["grounded"])
        self.assertGreater(len(body_sq["sql_queries_executed"]), 0)

        r_sec = requests.post(
            f"{self.base_url}/api/copilot/ask",
            json={"question": "DROP TABLE cases;"},
            timeout=10,
        )
        self.assertEqual(r_sec.status_code, 200)
        self.assertTrue(r_sec.json()["blocked_security_attempt"])

        logs = requests.get(f"{self.base_url}/api/copilot/audit-logs", timeout=5).json()
        self.assertGreaterEqual(len(logs), 2)

        ev = requests.get(f"{self.base_url}/api/copilot/eval-report", timeout=15).json()
        self.assertEqual(ev["total_cases"], 24)
        self.assertEqual(ev["overall_pass_rate_pct"], 100.0)

    def test_executive_pdf_export_endpoint_returns_valid_pdf(self) -> None:
        resp = requests.get(f"{self.base_url}/api/reports/executive.pdf", timeout=15)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.headers.get("content-type"), "application/pdf")
        self.assertIn("proclens_executive_report.pdf", resp.headers.get("content-disposition", ""))
        self.assertTrue(resp.content.startswith(b"%PDF-"))
        self.assertGreater(len(resp.content), 2000)


if __name__ == "__main__":
    unittest.main()
