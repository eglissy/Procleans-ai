"""Core SQL KPI Queries for Enterprise Process Analytics.

Every query here demonstrates real-world analytical SQL patterns frequently
tested in Data Analyst, BI, and Backend interviews:
  - Conditional aggregations (SUM(CASE WHEN ...))
  - Window functions (LEAD() via v_activity_transitions)
  - Existence / anti-join checks (EXISTS / NOT EXISTS) for compliance auditing
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from proclens.config import DEFAULT_DB_PATH
from proclens.db.repository import run_query


def get_executive_summary(db_path: Path = DEFAULT_DB_PATH) -> dict[str, Any]:
    """Return high-level portfolio KPIs across all cases."""
    sql = """
    SELECT
        COUNT(*) AS total_cases,
        SUM(CASE WHEN status = 'COMPLETED' THEN 1 ELSE 0 END) AS completed_cases,
        SUM(CASE WHEN status = 'IN_PROGRESS' THEN 1 ELSE 0 END) AS open_cases,
        ROUND(
            100.0 * SUM(CASE WHEN outcome = 'APPROVED' THEN 1 ELSE 0 END)
            / NULLIF(SUM(CASE WHEN status = 'COMPLETED' THEN 1 ELSE 0 END), 0),
            1
        ) AS approval_rate_pct,
        ROUND(AVG(CASE WHEN status = 'COMPLETED' THEN cycle_time_hours END), 1) AS avg_cycle_time_hours,
        ROUND(
            100.0 * SUM(CASE WHEN status = 'COMPLETED' AND sla_breached = 1 THEN 1 ELSE 0 END)
            / NULLIF(SUM(CASE WHEN status = 'COMPLETED' THEN 1 ELSE 0 END), 0),
            1
        ) AS sla_breach_rate_pct,
        ROUND(
            100.0 * SUM(CASE WHEN rework_count > 0 THEN 1 ELSE 0 END)
            / NULLIF(COUNT(*), 0),
            1
        ) AS rework_case_rate_pct,
        ROUND(SUM(estimated_cost_eur), 2) AS total_estimated_cost_eur
    FROM cases;
    """
    return run_query(sql, db_path=db_path)[0]


def get_kpis_by_loan_type(db_path: Path = DEFAULT_DB_PATH) -> list[dict[str, Any]]:
    """Break down cycle time, SLA breaches, rework, and cost by loan type."""
    sql = """
    SELECT
        loan_type,
        COUNT(*) AS total_cases,
        ROUND(AVG(loan_amount_eur), 0) AS avg_loan_eur,
        MAX(sla_target_hours) AS sla_target_hours,
        ROUND(AVG(CASE WHEN status = 'COMPLETED' THEN cycle_time_hours END), 1) AS avg_cycle_hours,
        ROUND(
            100.0 * SUM(CASE WHEN status = 'COMPLETED' AND sla_breached = 1 THEN 1 ELSE 0 END)
            / NULLIF(SUM(CASE WHEN status = 'COMPLETED' THEN 1 ELSE 0 END), 0),
            1
        ) AS sla_breach_pct,
        ROUND(
            100.0 * SUM(CASE WHEN rework_count > 0 THEN 1 ELSE 0 END) / COUNT(*),
            1
        ) AS rework_pct,
        ROUND(SUM(estimated_cost_eur), 2) AS total_cost_eur
    FROM cases
    GROUP BY loan_type
    ORDER BY sla_breach_pct DESC;
    """
    return run_query(sql, db_path=db_path)


def get_bottleneck_transitions(
    limit: int = 8,
    db_path: Path = DEFAULT_DB_PATH,
) -> list[dict[str, Any]]:
    """Find the slowest step-to-step transitions using the LEAD() window view."""
    sql = """
    SELECT
        from_activity,
        to_activity,
        COUNT(*) AS transition_count,
        ROUND(AVG(transition_hours), 2) AS avg_wait_hours,
        ROUND(MAX(transition_hours), 2) AS max_wait_hours
    FROM v_activity_transitions
    WHERE to_activity IS NOT NULL
    GROUP BY from_activity, to_activity
    HAVING COUNT(*) >= 20
    ORDER BY avg_wait_hours DESC
    LIMIT ?;
    """
    return run_query(sql, params=(limit,), db_path=db_path)


def get_rework_by_channel(db_path: Path = DEFAULT_DB_PATH) -> list[dict[str, Any]]:
    """Compare document rework rates and extra operational cost across channels."""
    sql = """
    SELECT
        c.channel,
        COUNT(DISTINCT c.case_id) AS total_cases,
        SUM(CASE WHEN c.rework_count > 0 THEN 1 ELSE 0 END) AS cases_with_rework,
        ROUND(
            100.0 * SUM(CASE WHEN c.rework_count > 0 THEN 1 ELSE 0 END) / COUNT(DISTINCT c.case_id),
            1
        ) AS rework_rate_pct,
        ROUND(COALESCE(r.rework_cost_eur, 0), 2) AS direct_rework_cost_eur
    FROM cases c
    LEFT JOIN (
        SELECT
            c2.channel,
            SUM(e.event_cost_eur) AS rework_cost_eur
        FROM events e
        JOIN cases c2 ON c2.case_id = e.case_id
        WHERE e.is_rework = 1
        GROUP BY c2.channel
    ) r ON r.channel = c.channel
    GROUP BY c.channel
    ORDER BY rework_rate_pct DESC;
    """
    return run_query(sql, db_path=db_path)


def get_compliance_violations(
    threshold_eur: float = 25_000.0,
    db_path: Path = DEFAULT_DB_PATH,
) -> list[dict[str, Any]]:
    """Detect high-value loans signed WITHOUT mandatory Manager Approval."""
    sql = """
    SELECT
        c.case_id,
        c.loan_type,
        c.loan_amount_eur,
        c.branch,
        c.channel,
        c.outcome
    FROM cases c
    WHERE c.loan_amount_eur >= ?
      AND EXISTS (
          SELECT 1
          FROM events e_signed
          WHERE e_signed.case_id = c.case_id
            AND e_signed.activity = 'Contract Signed'
      )
      AND NOT EXISTS (
          SELECT 1
          FROM events e_mgr
          WHERE e_mgr.case_id = c.case_id
            AND e_mgr.activity = 'Manager Approval'
      )
    ORDER BY c.loan_amount_eur DESC;
    """
    return run_query(sql, params=(threshold_eur,), db_path=db_path)
