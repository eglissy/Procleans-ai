"""End-to-end Phase 3 Demo: Train, Benchmark & Score Live Open Loans with ML."""

from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from proclens.config import DEFAULT_DB_PATH, DEFAULT_EVENT_LOG_CSV
from proclens.data.generator import generate_loan_event_log
from proclens.db.repository import ingest_event_log_csv
from proclens.ml import predict_open_cases_risk, train_and_evaluate_sla_model


def main() -> None:
    if not DEFAULT_DB_PATH.exists():
        print("[Setup] Database not found; running Phase 1 ingestion first...")
        csv_path = generate_loan_event_log(output_csv=DEFAULT_EVENT_LOG_CSV)
        ingest_event_log_csv(csv_path=csv_path, db_path=DEFAULT_DB_PATH)

    print("=" * 82)
    print(" PROCLENS AI - PHASE 3: ML SLA BREACH RISK PREDICTOR (LEAK-FREE PREFIXES)")
    print("=" * 82)

    print("\n[1/3] Training & Benchmarking 3 Models (GroupShuffleSplit by case_id)...")
    report = train_and_evaluate_sla_model(db_path=DEFAULT_DB_PATH)
    print(
        f"      Train: {report.total_training_snapshots} prefix snapshots "
        f"({report.unique_train_cases} unique cases)\n"
        f"      Test : {report.total_test_snapshots} prefix snapshots "
        f"({report.unique_test_cases} unique cases)\n"
        f"      Positive Class Rate (SLA Breached): {report.positive_class_rate_pct}%\n"
        f"      Champion Model: {report.champion_model} -> saved to {report.model_artifact_path}"
    )

    print("\n      Model Benchmark Comparison (Holdout Test Set):")
    print("      Model              | ROC-AUC | PR-AUC | Precision | Recall | F1     | TP / FP / FN / TN")
    print("      -------------------+---------+--------+-----------+--------+--------+------------------")
    for b in report.benchmarks:
        print(
            f"      {b.model_name:<18} | {b.roc_auc:<7.4f} | {b.pr_auc:<6.4f} | "
            f"{b.precision:<9.4f} | {b.recall:<6.4f} | {b.f1_score:<6.4f} | "
            f"{b.true_positives}/{b.false_positives}/{b.false_negatives}/{b.true_negatives}"
        )

    print("\n[2/3] Top Predictive Risk Drivers (Global Feature Importance):")
    for item in report.top_features:
        bar = "#" * max(1, int(item.importance * 40))
        print(f"      - {item.feature:<34} {item.importance:.4f}  {bar}")

    print("\n[3/3] Scoring Active In-Flight Open Loans (Live Risk Watchlist):")
    predictions = predict_open_cases_risk(db_path=DEFAULT_DB_PATH)
    counts = Counter(p.risk_level for p in predictions)
    print(
        f"      Scored {len(predictions)} open cases -> "
        f"CRITICAL: {counts['CRITICAL']} | HIGH: {counts['HIGH']} | "
        f"MEDIUM: {counts['MEDIUM']} | LOW: {counts['LOW']}"
    )

    print("\n      Top 8 Highest-Risk Active Loans Requiring Immediate Action:")
    for p in predictions[:8]:
        print(
            f"      - {p.case_id} [{p.risk_level:<8} | {p.breach_probability * 100:5.1f}%] "
            f"{p.loan_type} ({p.loan_amount_eur:,.0f} EUR, {p.branch}) | "
            f"At: {p.current_activity} ({p.elapsed_hours:.1f}h / {p.sla_target_hours:.0f}h)"
        )
        print(f"        Reasons: {'; '.join(p.risk_reasons)}")
        print(f"        Action : {p.recommended_action}")


if __name__ == "__main__":
    main()
