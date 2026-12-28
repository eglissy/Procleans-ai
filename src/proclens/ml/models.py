"""Pydantic v2 schemas for ML training reports and live SLA risk predictions."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class ModelBenchmark(BaseModel):
    """Evaluation metrics for one candidate classifier on the holdout test set."""

    model_name: str
    roc_auc: float
    pr_auc: float
    precision: float
    recall: float
    f1_score: float
    true_positives: int
    false_positives: int
    true_negatives: int
    false_negatives: int


class FeatureImportanceItem(BaseModel):
    """Global feature importance score from the champion model."""

    feature: str
    importance: float


class TrainingReport(BaseModel):
    """Full benchmark and metadata for the trained SLA Breach Risk model."""

    champion_model: str
    model_artifact_path: str
    total_training_snapshots: int
    total_test_snapshots: int
    unique_train_cases: int
    unique_test_cases: int
    positive_class_rate_pct: float
    benchmarks: list[ModelBenchmark]
    top_features: list[FeatureImportanceItem]


class OpenCaseRiskPrediction(BaseModel):
    """Live SLA breach risk score and actionable explanation for an open case."""

    case_id: str
    loan_type: str
    loan_amount_eur: float
    branch: str
    channel: str
    current_activity: str
    elapsed_hours: float
    sla_target_hours: float
    elapsed_to_sla_pct: float
    breach_probability: float = Field(ge=0.0, le=1.0)
    risk_level: Literal["CRITICAL", "HIGH", "MEDIUM", "LOW"]
    risk_reasons: list[str]
    recommended_action: str
