"""Model Training, Benchmarking & Champion Selection for SLA Breach Prediction.

Trains and benchmarks 3 scikit-learn pipelines using a strict GroupShuffleSplit
on `case_id` (ensuring prefixes from the same loan NEVER leak across train/test):
  1. LogisticRegression (interpretable baseline)
  2. RandomForestClassifier
  3. GradientBoostingClassifier

Persists the highest ROC-AUC champion pipeline using joblib for live scoring.
"""

from __future__ import annotations

import json
from pathlib import Path

import joblib
import numpy as np
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import GradientBoostingClassifier, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    average_precision_score,
    confusion_matrix,
    precision_recall_fscore_support,
    roc_auc_score,
)
from sklearn.model_selection import GroupShuffleSplit
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from proclens.config import DEFAULT_DB_PATH, PROJECT_ROOT
from proclens.ml.features import (
    ALL_MODEL_FEATURES,
    CATEGORICAL_FEATURES,
    NUMERIC_FEATURES,
    build_training_dataset,
)
from proclens.ml.models import (
    FeatureImportanceItem,
    ModelBenchmark,
    TrainingReport,
)

DEFAULT_MODEL_PATH = PROJECT_ROOT / "models" / "sla_risk_model.joblib"
DEFAULT_METRICS_PATH = PROJECT_ROOT / "models" / "sla_risk_metrics.json"


def _build_preprocessor() -> ColumnTransformer:
    return ColumnTransformer(
        transformers=[
            ("num", StandardScaler(), NUMERIC_FEATURES),
            (
                "cat",
                OneHotEncoder(handle_unknown="ignore", sparse_output=False),
                CATEGORICAL_FEATURES,
            ),
        ]
    )


def _extract_feature_importances(
    pipeline: Pipeline,
    top_k: int = 10,
) -> list[FeatureImportanceItem]:
    """Extract normalized global feature importances from tree or linear models."""
    pre: ColumnTransformer = pipeline.named_steps["preprocessor"]
    clf = pipeline.named_steps["classifier"]
    feature_names = list(pre.get_feature_names_out())

    if hasattr(clf, "feature_importances_"):
        raw = np.asarray(clf.feature_importances_, dtype=float)
    elif hasattr(clf, "coef_"):
        raw = np.abs(np.asarray(clf.coef_[0], dtype=float))
        total = raw.sum()
        raw = raw / total if total > 0 else raw
    else:
        return []

    paired = sorted(
        zip(feature_names, raw, strict=True),
        key=lambda x: x[1],
        reverse=True,
    )
    return [
        FeatureImportanceItem(
            feature=name.replace("num__", "").replace("cat__", ""),
            importance=round(float(score), 4),
        )
        for name, score in paired[:top_k]
    ]


def train_and_evaluate_sla_model(
    db_path: Path = DEFAULT_DB_PATH,
    model_output_path: Path = DEFAULT_MODEL_PATH,
    metrics_output_path: Path = DEFAULT_METRICS_PATH,
    random_state: int = 42,
) -> TrainingReport:
    """Train, benchmark, and persist the champion SLA Breach Risk ML pipeline."""
    df = build_training_dataset(db_path=db_path)
    if df.empty or df["sla_breached"].nunique() < 2:
        raise ValueError("Insufficient historical cases with both SLA outcomes for training.")

    X = df[ALL_MODEL_FEATURES]
    y = df["sla_breached"].astype(int).to_numpy()
    groups = df["case_id"].to_numpy()

    # GroupShuffleSplit prevents prefix snapshots of the same case leaking into test
    splitter = GroupShuffleSplit(n_splits=1, test_size=0.25, random_state=random_state)
    train_idx, test_idx = next(splitter.split(X, y, groups=groups))

    X_train, X_test = X.iloc[train_idx], X.iloc[test_idx]
    y_train, y_test = y[train_idx], y[test_idx]

    candidates: dict[str, object] = {
        "LogisticRegression": LogisticRegression(
            max_iter=1000,
            class_weight="balanced",
            random_state=random_state,
        ),
        "RandomForest": RandomForestClassifier(
            n_estimators=200,
            max_depth=8,
            min_samples_leaf=5,
            class_weight="balanced",
            random_state=random_state,
        ),
        "GradientBoosting": GradientBoostingClassifier(
            n_estimators=150,
            learning_rate=0.05,
            max_depth=3,
            random_state=random_state,
        ),
    }

    benchmarks: list[ModelBenchmark] = []
    trained_pipelines: dict[str, Pipeline] = {}

    for name, estimator in candidates.items():
        pipe = Pipeline(
            steps=[
                ("preprocessor", _build_preprocessor()),
                ("classifier", estimator),
            ]
        )
        pipe.fit(X_train, y_train)
        probs = pipe.predict_proba(X_test)[:, 1]
        preds = (probs >= 0.5).astype(int)

        roc_auc = float(roc_auc_score(y_test, probs))
        pr_auc = float(average_precision_score(y_test, probs))
        precision, recall, f1, _ = precision_recall_fscore_support(
            y_test, preds, average="binary", zero_division=0
        )
        tn, fp, fn, tp = confusion_matrix(y_test, preds, labels=[0, 1]).ravel()

        benchmarks.append(
            ModelBenchmark(
                model_name=name,
                roc_auc=round(roc_auc, 4),
                pr_auc=round(pr_auc, 4),
                precision=round(float(precision), 4),
                recall=round(float(recall), 4),
                f1_score=round(float(f1), 4),
                true_positives=int(tp),
                false_positives=int(fp),
                true_negatives=int(tn),
                false_negatives=int(fn),
            )
        )
        trained_pipelines[name] = pipe

    benchmarks.sort(key=lambda b: b.roc_auc, reverse=True)
    champion_name = benchmarks[0].model_name
    champion_pipe = trained_pipelines[champion_name]

    model_output_path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(champion_pipe, model_output_path)

    report = TrainingReport(
        champion_model=champion_name,
        model_artifact_path=str(model_output_path),
        total_training_snapshots=len(X_train),
        total_test_snapshots=len(X_test),
        unique_train_cases=int(df.iloc[train_idx]["case_id"].nunique()),
        unique_test_cases=int(df.iloc[test_idx]["case_id"].nunique()),
        positive_class_rate_pct=round(100.0 * float(y.mean()), 1),
        benchmarks=benchmarks,
        top_features=_extract_feature_importances(champion_pipe, top_k=8),
    )

    metrics_output_path.parent.mkdir(parents=True, exist_ok=True)
    metrics_output_path.write_text(
        json.dumps(report.model_dump(), indent=2),
        encoding="utf-8",
    )

    return report
