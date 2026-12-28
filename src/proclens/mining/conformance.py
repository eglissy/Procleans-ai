"""Enterprise Conformance Checking & Compliance Auditing Engine.

Checks every completed case against declarative & sequence process rules
(inspired by Declare / LTL conformance checking in Process Mining):
  - RULE_01 (HIGH): Loans >= 25,000 EUR MUST have Manager Approval BEFORE Contract Signed.
  - RULE_02 (HIGH): Risk Assessment MUST precede Contract Signed.
  - RULE_03 (MEDIUM): Credit Score Check MUST precede Risk Assessment.
  - RULE_04 (MEDIUM): Excessive Rework (>= 2 missing-document loops).
  - RULE_05 (LOW): SLA Target Breach.
"""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path

from proclens.config import DEFAULT_DB_PATH
from proclens.db.repository import run_query
from proclens.mining.models import ConformanceReport, ConformanceViolation


def _first_index(activities: list[str], target: str) -> int | None:
    try:
        return activities.index(target)
    except ValueError:
        return None


def run_conformance_check(
    db_path: Path = DEFAULT_DB_PATH,
    manager_approval_threshold_eur: float = 25_000.0,
) -> ConformanceReport:
    """Run declarative conformance rules across all completed cases."""
    rows = run_query(
        """
        SELECT
            c.case_id,
            c.loan_type,
            c.loan_amount_eur,
            c.branch,
            c.cycle_time_hours,
            c.sla_target_hours,
            c.sla_breached,
            e.activity
        FROM cases c
        JOIN events e ON e.case_id = c.case_id
        WHERE c.status = 'COMPLETED'
        ORDER BY c.case_id, e.timestamp, e.event_id
        """,
        db_path=db_path,
    )

    traces: dict[str, list[str]] = defaultdict(list)
    meta: dict[str, dict] = {}
    for r in rows:
        cid = r["case_id"]
        traces[cid].append(r["activity"])
        if cid not in meta:
            meta[cid] = dict(r)

    violations: list[ConformanceViolation] = []
    violations_by_rule: dict[str, int] = defaultdict(int)
    non_conformant_cases: set[str] = set()
    high_severity_exposure = 0.0

    for cid, acts in traces.items():
        m = meta[cid]
        amount = float(m["loan_amount_eur"])
        loan_type = str(m["loan_type"])
        branch = str(m["branch"])

        idx_credit = _first_index(acts, "Credit Score Check")
        idx_risk = _first_index(acts, "Risk Assessment")
        idx_mgr = _first_index(acts, "Manager Approval")
        idx_signed = _first_index(acts, "Contract Signed")

        # RULE_01: Mandatory Manager Approval before Contract Signed for >= 25,000 EUR
        if idx_signed is not None and amount >= manager_approval_threshold_eur:
            if idx_mgr is None or idx_mgr > idx_signed:
                violations.append(
                    ConformanceViolation(
                        case_id=cid,
                        rule_id="RULE_01",
                        rule_name="Mandatory Manager Approval",
                        severity="high",
                        description=(
                            f"Loan of {amount:,.0f} EUR signed without prior Manager Approval."
                        ),
                        loan_type=loan_type,
                        loan_amount_eur=amount,
                        branch=branch,
                        financial_exposure_eur=amount,
                    )
                )
                violations_by_rule["RULE_01: Mandatory Manager Approval"] += 1
                non_conformant_cases.add(cid)
                high_severity_exposure += amount

        # RULE_02: Risk Assessment must precede Contract Signed
        if idx_signed is not None and (idx_risk is None or idx_risk > idx_signed):
            violations.append(
                ConformanceViolation(
                    case_id=cid,
                    rule_id="RULE_02",
                    rule_name="Risk Assessment Precedence",
                    severity="high",
                    description="Contract signed without a preceding Risk Assessment.",
                    loan_type=loan_type,
                    loan_amount_eur=amount,
                    branch=branch,
                    financial_exposure_eur=amount,
                )
            )
            violations_by_rule["RULE_02: Risk Assessment Precedence"] += 1
            non_conformant_cases.add(cid)
            high_severity_exposure += amount

        # RULE_03: Credit Score Check must precede Risk Assessment
        if idx_risk is not None and (idx_credit is None or idx_credit > idx_risk):
            violations.append(
                ConformanceViolation(
                    case_id=cid,
                    rule_id="RULE_03",
                    rule_name="Credit Check Precedence",
                    severity="medium",
                    description="Risk Assessment performed without prior Credit Score Check.",
                    loan_type=loan_type,
                    loan_amount_eur=amount,
                    branch=branch,
                )
            )
            violations_by_rule["RULE_03: Credit Check Precedence"] += 1
            non_conformant_cases.add(cid)

        # RULE_04: Excessive Rework Loops (>= 2 requests for missing documents)
        missing_doc_count = acts.count("Request Missing Documents")
        if missing_doc_count >= 2:
            violations.append(
                ConformanceViolation(
                    case_id=cid,
                    rule_id="RULE_04",
                    rule_name="Excessive Document Rework",
                    severity="medium",
                    description=(
                        f"Case looped through missing-document rework {missing_doc_count} times."
                    ),
                    loan_type=loan_type,
                    loan_amount_eur=amount,
                    branch=branch,
                )
            )
            violations_by_rule["RULE_04: Excessive Document Rework"] += 1
            non_conformant_cases.add(cid)

        # RULE_05: SLA Compliance
        if int(m["sla_breached"]) == 1:
            violations.append(
                ConformanceViolation(
                    case_id=cid,
                    rule_id="RULE_05",
                    rule_name="SLA Target Breach",
                    severity="low",
                    description=(
                        f"Completed in {m['cycle_time_hours']}h vs SLA target "
                        f"{m['sla_target_hours']}h."
                    ),
                    loan_type=loan_type,
                    loan_amount_eur=amount,
                    branch=branch,
                )
            )
            violations_by_rule["RULE_05: SLA Target Breach"] += 1
            non_conformant_cases.add(cid)

    total_checked = len(traces)
    non_conf_count = len(non_conformant_cases)
    conf_count = total_checked - non_conf_count
    fitness_pct = round(100.0 * conf_count / total_checked, 1) if total_checked else 100.0

    # Sort violations so high-severity & highest loan exposure appear first
    severity_rank = {"high": 0, "medium": 1, "low": 2}
    violations.sort(key=lambda v: (severity_rank[v.severity], -v.loan_amount_eur))

    return ConformanceReport(
        total_checked_cases=total_checked,
        conformant_cases=conf_count,
        non_conformant_cases=non_conf_count,
        fitness_score_pct=fitness_pct,
        high_severity_exposure_eur=round(high_severity_exposure, 2),
        violations_by_rule=dict(violations_by_rule),
        violations=violations,
    )
