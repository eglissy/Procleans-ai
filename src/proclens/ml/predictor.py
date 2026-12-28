"""Live SLA Breach Risk Scorer & Business Explanation Engine for Open Cases."""

from __future__ import annotations

from pathlib import Path

import joblib

from proclens.config import DEFAULT_DB_PATH
from proclens.ml.features import ALL_MODEL_FEATURES, build_open_cases_dataset
from proclens.ml.models import OpenCaseRiskPrediction
from proclens.ml.trainer import DEFAULT_MODEL_PATH, train_and_evaluate_sla_model


def _classify_risk_level(prob: float) -> str:
    if prob >= 0.75:
        return "CRITICAL"
    if prob >= 0.50:
        return "HIGH"
    if prob >= 0.25:
        return "MEDIUM"
    return "LOW"


def _explain_case_risk(row: dict, prob: float) -> tuple[list[str], str]:
    """Generate transparent, human-readable business reasons & recommended action."""
    reasons: list[str] = []

    ratio_pct = float(row["elapsed_to_sla_ratio"]) * 100.0
    if ratio_pct >= 80.0:
        reasons.append(
            f"Already consumed {ratio_pct:.0f}% of its {row['sla_target_hours']:.0f}h SLA budget"
        )
    elif ratio_pct >= 50.0:
        reasons.append(
            f"Over halfway ({ratio_pct:.0f}%) through its {row['sla_target_hours']:.0f}h SLA window"
        )

    if int(row["has_rework_so_far"]) == 1:
        reasons.append(
            f"Experienced {int(row['rework_events_so_far'])} document rework event(s)"
        )

    if int(row["requires_manager_approval"]) == 1:
        reasons.append(
            f"Loan >= 25,000 EUR ({row['loan_amount_eur']:,.0f} EUR) still requires Manager Approval queue"
        )

    if float(row["max_wait_so_far_hours"]) >= 25.0:
        reasons.append(
            f"Experienced a severe bottleneck wait of {row['max_wait_so_far_hours']:.1f}h"
        )

    if row["loan_type"] == "Auto":
        reasons.append("Auto loans carry a tight 72h SLA with frequent Risk Assessment delays")

    if not reasons:
        reasons.append("Standard progression within healthy SLA margins")

    if prob >= 0.75:
        action = "Escalate immediately to Senior Underwriter / Credit Committee (fast-track)."
    elif prob >= 0.50:
        action = "Prioritize in next daily queue review to prevent SLA breach."
    elif prob >= 0.25:
        action = "Monitor closely; assign dedicated owner before next handoff."
    else:
        action = "On track — no manual intervention needed."

    return reasons, action


def predict_open_cases_risk(
    db_path: Path = DEFAULT_DB_PATH,
    model_path: Path = DEFAULT_MODEL_PATH,
    auto_train_if_missing: bool = True,
) -> list[OpenCaseRiskPrediction]:
    """Score all currently IN_PROGRESS cases sorted from highest to lowest risk."""
    if not model_path.exists():
        if auto_train_if_missing:
            train_and_evaluate_sla_model(db_path=db_path, model_output_path=model_path)
        else:
            raise FileNotFoundError(f"Model artifact not found: {model_path}")

    df_open = build_open_cases_dataset(db_path=db_path)
    if df_open.empty:
        return []

    pipeline = joblib.load(model_path)
    probs = pipeline.predict_proba(df_open[ALL_MODEL_FEATURES])[:, 1]

    predictions: list[OpenCaseRiskPrediction] = []
    for (_, row), prob in zip(df_open.iterrows(), probs, strict=True):
        prob_val = round(float(prob), 4)
        row_dict = row.to_dict()
        reasons, action = _explain_case_risk(row_dict, prob_val)

        predictions.append(
            OpenCaseRiskPrediction(
                case_id=str(row_dict["case_id"]),
                loan_type=str(row_dict["loan_type"]),
                loan_amount_eur=float(row_dict["loan_amount_eur"]),
                branch=str(row_dict["branch"]),
                channel=str(row_dict["channel"]),
                current_activity=str(row_dict["current_activity"]),
                elapsed_hours=float(row_dict["elapsed_hours"]),
                sla_target_hours=float(row_dict["sla_target_hours"]),
                elapsed_to_sla_pct=round(float(row_dict["elapsed_to_sla_ratio"]) * 100.0, 1),
                breach_probability=prob_val,
                risk_level=_classify_risk_level(prob_val),
                risk_reasons=reasons,
                recommended_action=action,
            )
        )

    predictions.sort(key=lambda p: p.breach_probability, reverse=True)
    return predictions
