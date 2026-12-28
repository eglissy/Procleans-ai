"""Financial Impact & Process Improvement ROI Simulator.

Connects operational Process Mining metrics (rework loops, SLA breaches,
bottleneck waiting times) directly to EUR costs and annualized savings scenarios.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from proclens.config import DEFAULT_DB_PATH, SLA_BREACH_PENALTY_EUR
from proclens.db.repository import run_query
from proclens.mining.models import (
    CostDriver,
    FinancialImpactReport,
    WhatIfScenario,
)


def analyze_financial_impact(db_path: Path = DEFAULT_DB_PATH) -> FinancialImpactReport:
    """Compute operational costs, avoidable waste, and What-If ROI scenarios."""
    span_row = run_query(
        "SELECT MIN(started_at) AS min_ts, MAX(started_at) AS max_ts FROM cases",
        db_path=db_path,
    )[0]
    if span_row["min_ts"] and span_row["max_ts"]:
        d0 = datetime.strptime(span_row["min_ts"], "%Y-%m-%d %H:%M:%S")
        d1 = datetime.strptime(span_row["max_ts"], "%Y-%m-%d %H:%M:%S")
        observation_days = max(1, (d1 - d0).days)
    else:
        observation_days = 1

    annualization_factor = 365.0 / observation_days

    cost_row = run_query(
        """
        SELECT
            ROUND(COALESCE(SUM(estimated_cost_eur), 0), 2) AS total_cost,
            SUM(CASE WHEN status = 'COMPLETED' AND sla_breached = 1 THEN 1 ELSE 0 END) AS sla_breaches,
            SUM(CASE WHEN rework_count > 0 THEN 1 ELSE 0 END) AS rework_cases,
            COUNT(*) AS total_cases
        FROM cases
        """,
        db_path=db_path,
    )[0]

    rework_row = run_query(
        """
        SELECT
            ROUND(COALESCE(SUM(CASE WHEN is_rework = 1 THEN event_cost_eur ELSE 0 END), 0), 2) AS rework_cost,
            ROUND(COALESCE(SUM(CASE WHEN is_rework = 0 THEN event_cost_eur ELSE 0 END), 0), 2) AS normal_cost
        FROM events
        """,
        db_path=db_path,
    )[0]

    total_cost = float(cost_row["total_cost"])
    sla_breaches = int(cost_row["sla_breaches"] or 0)
    rework_cases = int(cost_row["rework_cases"] or 0)
    total_cases = int(cost_row["total_cases"] or 0)

    sla_penalty_cost = round(sla_breaches * SLA_BREACH_PENALTY_EUR, 2)
    rework_direct_cost = float(rework_row["rework_cost"])
    normal_cost = float(rework_row["normal_cost"])
    avoidable_waste = round(rework_direct_cost + sla_penalty_cost, 2)
    avoidable_waste_pct = (
        round(100.0 * avoidable_waste / total_cost, 1) if total_cost > 0 else 0.0
    )

    cost_drivers = [
        CostDriver(
            category="Standard Process Execution",
            affected_cases=total_cases,
            cost_eur=normal_cost,
            share_of_total_pct=round(100.0 * normal_cost / total_cost, 1) if total_cost else 0.0,
        ),
        CostDriver(
            category="SLA Breach Penalties / Churn Risk",
            affected_cases=sla_breaches,
            cost_eur=sla_penalty_cost,
            share_of_total_pct=round(100.0 * sla_penalty_cost / total_cost, 1) if total_cost else 0.0,
        ),
        CostDriver(
            category="Document Rework Loops",
            affected_cases=rework_cases,
            cost_eur=rework_direct_cost,
            share_of_total_pct=round(100.0 * rework_direct_cost / total_cost, 1) if total_cost else 0.0,
        ),
    ]

    # Scenario 1: Bring Branch/Partner rework rate down to Online benchmark (~9%)
    # Estimate ~65% reduction in Branch & Partner rework costs + ~25% fewer SLA breaches on rework cases
    branch_partner_rework = run_query(
        """
        SELECT
            ROUND(COALESCE(SUM(e.event_cost_eur), 0), 2) AS cost_eur,
            COUNT(DISTINCT e.case_id) AS cases_affected
        FROM events e
        JOIN cases c ON c.case_id = e.case_id
        WHERE e.is_rework = 1 AND c.channel IN ('Branch', 'Partner')
        """,
        db_path=db_path,
    )[0]
    bp_rework_cost = float(branch_partner_rework["cost_eur"] or 0.0)
    bp_rework_cases = int(branch_partner_rework["cases_affected"] or 0)

    # Hours currently spent waiting in Missing Document loops
    rework_wait_row = run_query(
        """
        SELECT ROUND(COALESCE(SUM(transition_hours), 0), 1) AS total_hours
        FROM v_activity_transitions
        WHERE from_activity = 'Request Missing Documents'
        """,
        db_path=db_path,
    )[0]
    rework_wait_hours = float(rework_wait_row["total_hours"] or 0.0)

    s1_period = round(bp_rework_cost * 0.65 + (bp_rework_cases * 0.25 * SLA_BREACH_PENALTY_EUR), 2)
    s1_hours = round(rework_wait_hours * 0.65, 1)

    # Scenario 2: Automate / triage Risk Assessment to cut queue waiting by 35%
    risk_wait_row = run_query(
        """
        SELECT
            ROUND(COALESCE(SUM(transition_hours), 0), 1) AS total_hours,
            COUNT(DISTINCT case_id) AS affected_cases
        FROM v_activity_transitions
        WHERE to_activity = 'Risk Assessment' AND transition_hours >= 20.0
        """,
        db_path=db_path,
    )[0]
    risk_bottleneck_hours = float(risk_wait_row["total_hours"] or 0.0)

    # Estimate cutting Risk Assessment delays eliminates ~45% of current SLA breach penalties
    s2_period = round(sla_penalty_cost * 0.45, 2)
    s2_hours = round(risk_bottleneck_hours * 0.35, 1)

    scenarios = [
        WhatIfScenario(
            scenario_name="Digital Document Pre-Validation (Branch & Partner)",
            assumptions=(
                "Introduce mandatory digital checklist at Branch/Partner intake, "
                "reducing missing-document rework by 65% (toward Online benchmark)."
            ),
            period_savings_eur=s1_period,
            annualized_savings_eur=round(s1_period * annualization_factor, 2),
            hours_saved=s1_hours,
        ),
        WhatIfScenario(
            scenario_name="Risk Assessment Auto-Triage & Workload Balancing",
            assumptions=(
                "Auto-approve low-risk Auto/Personal loans and rebalance Tirana HQ queue, "
                "cutting Risk Assessment wait times by 35% and SLA breaches by 45%."
            ),
            period_savings_eur=s2_period,
            annualized_savings_eur=round(s2_period * annualization_factor, 2),
            hours_saved=s2_hours,
        ),
    ]

    return FinancialImpactReport(
        observation_days=observation_days,
        total_process_cost_eur=total_cost,
        normal_execution_cost_eur=normal_cost,
        rework_direct_cost_eur=rework_direct_cost,
        sla_penalty_cost_eur=sla_penalty_cost,
        avoidable_waste_eur=avoidable_waste,
        avoidable_waste_pct=avoidable_waste_pct,
        cost_drivers=cost_drivers,
        what_if_scenarios=scenarios,
    )
