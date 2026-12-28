"""Realistic Enterprise Loan Approval Event-Log Generator.

Generates an event log (.csv) modeled after real banking credit workflows,
including realistic operational inefficiencies for Process Mining, ML, and AI
analytics to uncover:
  1. Bottlenecks in Risk Assessment for high-value loans (>= 20,000 EUR).
  2. Costly document rework loops driven mostly by Branch & Partner channels.
  3. Compliance violations where ~5% of high-value loans (>= 25,000 EUR)
     skip mandatory Manager Approval.
  4. Active in-flight (incomplete) cases for Phase 3 ML SLA risk prediction.
"""

from __future__ import annotations

import csv
import random
from datetime import datetime, timedelta
from pathlib import Path

from proclens.config import ACTIVITY_COSTS_EUR, DEFAULT_EVENT_LOG_CSV

LOAN_TYPES = ["Personal", "Auto", "SME Business", "Mortgage"]
LOAN_TYPE_WEIGHTS = [0.42, 0.23, 0.20, 0.15]

CHANNELS = ["Online", "Branch", "Partner"]
CHANNEL_WEIGHTS = [0.40, 0.42, 0.18]

BRANCHES = ["Tirana HQ", "Durres Branch", "Elbasan Branch", "Shkoder Branch", "Digital Hub"]
SEGMENTS = ["Retail", "Premium", "SME", "Corporate"]

RESOURCES: dict[str, list[str]] = {
    "Customer Portal": ["SYSTEM_PORTAL"],
    "Operations": ["OPS_01", "OPS_02", "OPS_03", "OPS_04"],
    "Automated Risk": ["SYSTEM_CREDIT_ENGINE"],
    "Risk & Underwriting": ["RISK_01", "RISK_02", "RISK_03"],
    "Credit Committee": ["MGR_01", "MGR_02"],
    "Legal": ["LEGAL_01", "LEGAL_02"],
    "Finance": ["FIN_01", "FIN_02"],
}


def _sample_loan_amount(rng: random.Random, loan_type: str) -> float:
    """Sample a realistic loan amount in EUR for the given loan type."""
    ranges = {
        "Personal": (2_000, 18_000),
        "Auto": (7_000, 35_000),
        "SME Business": (15_000, 120_000),
        "Mortgage": (45_000, 220_000),
    }
    low, high = ranges[loan_type]
    # Round to nearest 500 EUR for realism
    return float(round(rng.uniform(low, high) / 500) * 500)


def _sample_segment(rng: random.Random, loan_type: str, amount: float) -> str:
    if loan_type == "SME Business":
        return "Corporate" if amount >= 60_000 else "SME"
    if loan_type == "Mortgage" or amount >= 30_000:
        return rng.choices(["Premium", "Retail"], weights=[0.65, 0.35])[0]
    return rng.choices(["Retail", "Premium"], weights=[0.80, 0.20])[0]


def _make_event(
    case_id: str,
    activity: str,
    timestamp: datetime,
    department: str,
    resource: str,
    duration_minutes: int,
    is_rework: int,
    meta: dict[str, object],
) -> dict[str, object]:
    return {
        "case_id": case_id,
        "activity": activity,
        "timestamp": timestamp.strftime("%Y-%m-%d %H:%M:%S"),
        "department": department,
        "resource": resource,
        "duration_minutes": duration_minutes,
        "event_cost_eur": ACTIVITY_COSTS_EUR[activity],
        "is_rework": is_rework,
        **meta,
    }


def generate_loan_event_log(
    output_csv: Path = DEFAULT_EVENT_LOG_CSV,
    num_completed_cases: int = 750,
    num_open_cases: int = 50,
    seed: int = 42,
) -> Path:
    """Generate a deterministic, realistic Loan Approval event log CSV."""
    rng = random.Random(seed)
    output_csv.parent.mkdir(parents=True, exist_ok=True)

    start_date = datetime(2026, 1, 5, 8, 30, 0)
    total_cases = num_completed_cases + num_open_cases
    rows: list[dict[str, object]] = []

    for idx in range(1, total_cases + 1):
        is_open_case = idx > num_completed_cases
        case_id = f"LN-2026-{idx:04d}"

        loan_type = rng.choices(LOAN_TYPES, weights=LOAN_TYPE_WEIGHTS)[0]
        amount = _sample_loan_amount(rng, loan_type)
        channel = rng.choices(CHANNELS, weights=CHANNEL_WEIGHTS)[0]
        branch = (
            "Digital Hub"
            if channel == "Online"
            else rng.choices(BRANCHES[:-1], weights=[0.45, 0.22, 0.18, 0.15])[0]
        )
        segment = _sample_segment(rng, loan_type, amount)

        meta = {
            "loan_type": loan_type,
            "loan_amount_eur": amount,
            "channel": channel,
            "branch": branch,
            "customer_segment": segment,
        }

        # Spread completed cases over 150 days; open cases in the most recent 5 days
        if is_open_case:
            offset_hours = rng.uniform(150 * 24, 155 * 24)
        else:
            offset_hours = rng.uniform(0, 150 * 24)
        current_ts = start_date + timedelta(hours=offset_hours)

        # 1. Application Submitted
        rows.append(
            _make_event(
                case_id=case_id,
                activity="Application Submitted",
                timestamp=current_ts,
                department="Customer Portal" if channel == "Online" else "Operations",
                resource=(
                    "SYSTEM_PORTAL"
                    if channel == "Online"
                    else rng.choice(RESOURCES["Operations"])
                ),
                duration_minutes=rng.randint(5, 20),
                is_rework=0,
                meta=meta,
            )
        )

        # 2. Documents Verified (with realistic rework loops by channel!)
        # Online forms validate fields upfront (8% rework); Branch (26%) & Partner (34%) have higher rework
        rework_prob = {"Online": 0.08, "Branch": 0.26, "Partner": 0.34}[channel]
        current_ts += timedelta(hours=rng.uniform(1.0, 10.0))
        rows.append(
            _make_event(
                case_id=case_id,
                activity="Documents Verified",
                timestamp=current_ts,
                department="Operations",
                resource=rng.choice(RESOURCES["Operations"]),
                duration_minutes=rng.randint(15, 45),
                is_rework=0,
                meta=meta,
            )
        )

        rework_loops = 0
        while rng.random() < rework_prob and rework_loops < 2:
            rework_loops += 1
            current_ts += timedelta(hours=rng.uniform(2.0, 8.0))
            rows.append(
                _make_event(
                    case_id=case_id,
                    activity="Request Missing Documents",
                    timestamp=current_ts,
                    department="Operations",
                    resource=rng.choice(RESOURCES["Operations"]),
                    duration_minutes=rng.randint(10, 25),
                    is_rework=1,
                    meta=meta,
                )
            )
            # Customer takes 14 to 52 hours to bring missing documents
            current_ts += timedelta(hours=rng.uniform(14.0, 52.0))
            rows.append(
                _make_event(
                    case_id=case_id,
                    activity="Documents Verified",
                    timestamp=current_ts,
                    department="Operations",
                    resource=rng.choice(RESOURCES["Operations"]),
                    duration_minutes=rng.randint(15, 40),
                    is_rework=1,
                    meta=meta,
                )
            )
            # Second loop is less likely than the first
            rework_prob *= 0.35

        # Stop some open cases early (in-flight right after document verification)
        if is_open_case and rng.random() < 0.35:
            continue

        # 3. Credit Score Check (Automated, fast)
        current_ts += timedelta(hours=rng.uniform(0.2, 2.0))
        rows.append(
            _make_event(
                case_id=case_id,
                activity="Credit Score Check",
                timestamp=current_ts,
                department="Automated Risk",
                resource="SYSTEM_CREDIT_ENGINE",
                duration_minutes=rng.randint(1, 5),
                is_rework=0,
                meta=meta,
            )
        )

        # Quick automated rejection for low credit score (~12%)
        if not is_open_case and rng.random() < 0.12:
            current_ts += timedelta(hours=rng.uniform(1.0, 6.0))
            rows.append(
                _make_event(
                    case_id=case_id,
                    activity="Application Rejected",
                    timestamp=current_ts,
                    department="Automated Risk",
                    resource="SYSTEM_CREDIT_ENGINE",
                    duration_minutes=5,
                    is_rework=0,
                    meta=meta,
                )
            )
            continue

        # 4. Risk Assessment — MAJOR BOTTLENECK for high-value loans & Tirana HQ!
        if amount >= 20_000 or loan_type in ("SME Business", "Mortgage"):
            wait_hours = rng.uniform(22.0, 74.0)
            if branch == "Tirana HQ":
                wait_hours *= 1.25  # Extra queue congestion at HQ
            proc_minutes = rng.randint(60, 180)
        else:
            wait_hours = rng.uniform(4.0, 18.0)
            proc_minutes = rng.randint(20, 60)

        current_ts += timedelta(hours=wait_hours)
        rows.append(
            _make_event(
                case_id=case_id,
                activity="Risk Assessment",
                timestamp=current_ts,
                department="Risk & Underwriting",
                resource=rng.choice(RESOURCES["Risk & Underwriting"]),
                duration_minutes=proc_minutes,
                is_rework=0,
                meta=meta,
            )
        )

        # Stop remaining open cases here (waiting for Manager Approval or Contract)
        if is_open_case:
            continue

        # Risk rejection (~14%)
        if rng.random() < 0.14:
            current_ts += timedelta(hours=rng.uniform(2.0, 10.0))
            rows.append(
                _make_event(
                    case_id=case_id,
                    activity="Application Rejected",
                    timestamp=current_ts,
                    department="Risk & Underwriting",
                    resource=rng.choice(RESOURCES["Risk & Underwriting"]),
                    duration_minutes=15,
                    is_rework=0,
                    meta=meta,
                )
            )
            continue

        # 5. Manager Approval — Mandatory for loans >= 25,000 EUR
        # Intentional Compliance Violation: ~6% of high-value loans skip this step!
        requires_manager = amount >= 25_000
        skipped_for_violation = requires_manager and (rng.random() < 0.06)

        if requires_manager and not skipped_for_violation:
            current_ts += timedelta(hours=rng.uniform(8.0, 36.0))
            rows.append(
                _make_event(
                    case_id=case_id,
                    activity="Manager Approval",
                    timestamp=current_ts,
                    department="Credit Committee",
                    resource=rng.choice(RESOURCES["Credit Committee"]),
                    duration_minutes=rng.randint(15, 50),
                    is_rework=0,
                    meta=meta,
                )
            )
            # Manager rejects ~6% of escalated cases
            if rng.random() < 0.06:
                current_ts += timedelta(hours=rng.uniform(1.0, 6.0))
                rows.append(
                    _make_event(
                        case_id=case_id,
                        activity="Application Rejected",
                        timestamp=current_ts,
                        department="Credit Committee",
                        resource=rng.choice(RESOURCES["Credit Committee"]),
                        duration_minutes=10,
                        is_rework=0,
                        meta=meta,
                    )
                )
                continue

        # 6. Contract Signed
        current_ts += timedelta(hours=rng.uniform(4.0, 24.0))
        rows.append(
            _make_event(
                case_id=case_id,
                activity="Contract Signed",
                timestamp=current_ts,
                department="Legal",
                resource=rng.choice(RESOURCES["Legal"]),
                duration_minutes=rng.randint(20, 45),
                is_rework=0,
                meta=meta,
            )
        )

        # 7. Loan Disbursed
        current_ts += timedelta(hours=rng.uniform(2.0, 14.0))
        rows.append(
            _make_event(
                case_id=case_id,
                activity="Loan Disbursed",
                timestamp=current_ts,
                department="Finance",
                resource=rng.choice(RESOURCES["Finance"]),
                duration_minutes=rng.randint(10, 25),
                is_rework=0,
                meta=meta,
            )
        )

    fieldnames = [
        "case_id",
        "activity",
        "timestamp",
        "department",
        "resource",
        "duration_minutes",
        "event_cost_eur",
        "is_rework",
        "loan_type",
        "loan_amount_eur",
        "channel",
        "branch",
        "customer_segment",
    ]

    with output_csv.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    return output_csv
