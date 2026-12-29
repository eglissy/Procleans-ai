"""Automated tests for Issue #3: RBAC Auth, Permissions & AST Row-Level Security."""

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

from proclens.ai import execute_safe_sql, validate_sql_ast
from proclens.api.app import create_app
from proclens.auth import (
    authenticate_user,
    create_access_token,
    ensure_auth_seeded,
    verify_access_token,
)
from proclens.data.generator import generate_loan_event_log
from proclens.db.repository import ingest_event_log_csv
from proclens.ml import train_and_evaluate_sla_model


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class TestPhase7RBACAndRowLevelSecurity(unittest.TestCase):
    """Verify RBAC tokens, role permissions, branch isolation, and SQL AST RLS."""

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory()
        tmp_dir = Path(cls._tmp.name)
        cls.csv_path = tmp_dir / "rbac_events.csv"
        cls.db_path = tmp_dir / "rbac_proclens.db"
        cls.model_path = tmp_dir / "rbac_model.joblib"
        cls.metrics_path = tmp_dir / "rbac_metrics.json"
        cls.eval_path = tmp_dir / "rbac_eval.json"

        generate_loan_event_log(
            output_csv=cls.csv_path,
            num_completed_cases=300,
            num_open_cases=30,
            seed=42,
        )
        ingest_event_log_csv(csv_path=cls.csv_path, db_path=cls.db_path)
        ensure_auth_seeded(db_path=cls.db_path)
        train_and_evaluate_sla_model(
            db_path=cls.db_path,
            model_output_path=cls.model_path,
            metrics_output_path=cls.metrics_path,
        )

        cls.port = _free_port()
        cls.base_url = f"http://127.0.0.1:{cls.port}"
        app = create_app(
            db_path=cls.db_path,
            model_path=cls.model_path,
            metrics_path=cls.metrics_path,
            eval_report_path=cls.eval_path,
        )
        config = uvicorn.Config(app, host="127.0.0.1", port=cls.port, log_level="error")
        cls._server = uvicorn.Server(config)
        cls._thread = threading.Thread(target=cls._server.run, daemon=True)
        cls._thread.start()

        for _ in range(50):
            try:
                if requests.get(f"{cls.base_url}/api/health", timeout=0.5).status_code == 200:
                    return
            except requests.RequestException:
                time.sleep(0.1)
        raise RuntimeError("RBAC test server failed to start.")

    @classmethod
    def tearDownClass(cls) -> None:
        cls._server.should_exit = True
        cls._thread.join(timeout=3.0)
        cls._tmp.cleanup()

    def _login(self, email: str, password: str) -> str:
        r = requests.post(
            f"{self.base_url}/api/auth/login",
            json={"email": email, "password": password},
            timeout=5,
        )
        self.assertEqual(r.status_code, 200)
        return r.json()["access_token"]

    def test_password_auth_token_signing_and_tamper_rejection(self) -> None:
        user = authenticate_user("ops.durres@proclens.local", "DurresDemo#2026", db_path=self.db_path)
        self.assertIsNotNone(user)
        assert user is not None
        self.assertEqual(user.role, "BRANCH_ANALYST")
        self.assertEqual(user.allowed_branch, "Durres Branch")

        self.assertIsNone(authenticate_user("ops.durres@proclens.local", "WrongPass", db_path=self.db_path))

        token = create_access_token(user)
        verified = verify_access_token(token)
        self.assertEqual(verified.email, user.email)
        self.assertEqual(verified.allowed_branch, "Durres Branch")

        with self.assertRaises(ValueError):
            verify_access_token(token[:-3] + "xyz")

    def test_sql_ast_row_level_security_injects_branch_predicate_and_blocks_users_table(self) -> None:
        # AI must NEVER read the `users` table
        blocked = validate_sql_ast("SELECT email, password_hash FROM users")
        self.assertFalse(blocked.is_safe)

        # Row-level branch isolation automatically injected into SQL AST
        val, rows = execute_safe_sql(
            "SELECT case_id, branch FROM cases",
            db_path=self.db_path,
            allowed_branch="Durres Branch",
        )
        self.assertTrue(val.is_safe)
        self.assertIn("Durres Branch", val.normalized_sql or "")
        self.assertGreater(len(rows), 0)
        self.assertTrue(all(r["branch"] == "Durres Branch" for r in rows))

    def test_branch_analyst_enforces_403_permissions_and_cross_branch_isolation(self) -> None:
        durres_token = self._login("ops.durres@proclens.local", "DurresDemo#2026")
        admin_token = self._login("admin@proclens.local", "AdminDemo#2026")
        durres_hdr = {"Authorization": f"Bearer {durres_token}"}
        admin_hdr = {"Authorization": f"Bearer {admin_token}"}

        # 1. Invalid token returns 401
        r_401 = requests.get(
            f"{self.base_url}/api/auth/me",
            headers={"Authorization": "Bearer invalid.token.here"},
            timeout=5,
        )
        self.assertEqual(r_401.status_code, 401)

        # 2. BRANCH_ANALYST blocked from admin-only endpoints (403)
        self.assertEqual(
            requests.get(f"{self.base_url}/api/copilot/audit-logs", headers=durres_hdr, timeout=5).status_code,
            403,
        )
        self.assertEqual(
            requests.post(f"{self.base_url}/api/ml/retrain", headers=durres_hdr, timeout=5).status_code,
            403,
        )
        self.assertEqual(
            requests.get(f"{self.base_url}/api/reports/executive.pdf", headers=durres_hdr, timeout=5).status_code,
            403,
        )

        # 3. Even if BRANCH_ANALYST requests Tirana HQ in query params, only Durres Branch is returned
        r_cases = requests.get(
            f"{self.base_url}/api/cases?branch=Tirana%20HQ&limit=50",
            headers=durres_hdr,
            timeout=5,
        ).json()
        self.assertGreater(r_cases["total"], 0)
        self.assertTrue(all(c["branch"] == "Durres Branch" for c in r_cases["cases"]))

        # 4. Direct access to a Tirana HQ case timeline returns 403 Forbidden
        tirana_case = requests.get(
            f"{self.base_url}/api/cases?branch=Tirana%20HQ&limit=1",
            headers=admin_hdr,
            timeout=5,
        ).json()["cases"][0]["case_id"]
        self.assertEqual(
            requests.get(f"{self.base_url}/api/cases/{tirana_case}", headers=durres_hdr, timeout=5).status_code,
            403,
        )

        # 5. AI Copilot SQL query for BRANCH_ANALYST automatically enforces Durres Branch RLS
        r_ai = requests.post(
            f"{self.base_url}/api/copilot/ask",
            headers=durres_hdr,
            json={"question": "Which branch has the slowest average cycle time?"},
            timeout=10,
        ).json()
        self.assertTrue(r_ai["grounded"])
        self.assertIn("Durres Branch", r_ai["sql_queries_executed"][0])
        self.assertNotIn("Tirana HQ", r_ai["answer"])


if __name__ == "__main__":
    unittest.main()
