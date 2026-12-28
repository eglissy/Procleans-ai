"""Central configuration for ProcLens AI."""

from pathlib import Path

# Project root directory: .../proclens-ai
PROJECT_ROOT = Path(__file__).resolve().parents[2]

DATA_DIR = PROJECT_ROOT / "data"
RAW_DATA_DIR = DATA_DIR / "raw"
PROCESSED_DATA_DIR = DATA_DIR / "processed"

DEFAULT_EVENT_LOG_CSV = RAW_DATA_DIR / "loan_approval_events.csv"
DEFAULT_DB_PATH = PROCESSED_DATA_DIR / "proclens.db"

# Business SLA targets (in hours) by loan type
SLA_TARGETS_HOURS: dict[str, float] = {
    "Personal": 72.0,
    "Auto": 72.0,
    "SME Business": 120.0,
    "Mortgage": 144.0,
}

# Estimated operational cost (EUR) per activity execution
ACTIVITY_COSTS_EUR: dict[str, float] = {
    "Application Submitted": 5.0,
    "Documents Verified": 18.0,
    "Request Missing Documents": 35.0,
    "Credit Score Check": 4.0,
    "Risk Assessment": 65.0,
    "Manager Approval": 45.0,
    "Contract Signed": 25.0,
    "Loan Disbursed": 15.0,
    "Application Rejected": 10.0,
}

# Estimated churn / penalty cost (EUR) when a case breaches its SLA
SLA_BREACH_PENALTY_EUR: float = 120.0
