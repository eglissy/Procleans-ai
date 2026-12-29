"""Enterprise Toolbelt for the ProcLens AI Analyst Copilot.

Wraps SQL execution (guarded by sqlglot AST validation), Process Mining
engines (Phase 2), and ML SLA Risk Prediction (Phase 3) behind a uniform
instrumented interface that captures execution traces and citations.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from proclens.ai.models import CopilotCitation, ToolExecutionTrace
from proclens.ai.sql_guard import execute_safe_sql
from proclens.config import DEFAULT_DB_PATH
from proclens.mining import (
    analyze_financial_impact,
    analyze_variants,
    discover_dfg,
    run_conformance_check,
)
from proclens.ml import predict_open_cases_risk
from proclens.ml.trainer import DEFAULT_MODEL_PATH

DATABASE_SCHEMA_CONTEXT = """
Allowed SQLite Analytical Tables & Views (READ-ONLY):
1. `cases`:
   - case_id (TEXT PK), process_id (INT), loan_type ('Personal'|'Auto'|'SME Business'|'Mortgage')
   - loan_amount_eur (REAL), channel ('Online'|'Branch'|'Partner')
   - branch ('Tirana HQ'|'Durres Branch'|'Elbasan Branch'|'Shkoder Branch'|'Digital Hub')
   - customer_segment ('Retail'|'Premium'|'SME'|'Corporate')
   - sla_target_hours (REAL), status ('COMPLETED'|'IN_PROGRESS'), outcome ('APPROVED'|'REJECTED'|'OPEN')
   - started_at (TEXT), completed_at (TEXT), cycle_time_hours (REAL)
   - sla_breached (0|1), rework_count (INT), estimated_cost_eur (REAL)
2. `events`:
   - event_id (INT PK), case_id (TEXT FK), activity (TEXT), department (TEXT), resource (TEXT)
   - timestamp (TEXT), duration_minutes (INT), event_cost_eur (REAL), is_rework (0|1)
3. `v_activity_transitions`:
   - case_id, loan_type, loan_amount_eur, branch, channel, from_activity, to_activity,
     from_department, to_department, from_timestamp, to_timestamp, transition_hours (REAL)
4. `processes`:
   - process_id (INT PK), name (TEXT), description (TEXT)
"""


class CopilotToolbelt:
    """Instrumented tool executor for ProcLensCopilot."""

    def __init__(
        self,
        db_path: Path = DEFAULT_DB_PATH,
        model_path: Path = DEFAULT_MODEL_PATH,
        allowed_branch: str | None = None,
    ) -> None:
        self.db_path = db_path
        self.model_path = model_path
        self.allowed_branch = allowed_branch

    def execute_tool(
        self,
        tool_name: str,
        arguments: dict[str, Any] | None = None,
    ) -> tuple[Any, ToolExecutionTrace, CopilotCitation | None]:
        """Dispatch a tool call, measure latency, and return data + trace + citation."""
        args = arguments or {}
        t0 = time.perf_counter()

        try:
            if tool_name == "execute_safe_sql":
                raw_sql = str(args.get("sql", ""))
                validation, rows = execute_safe_sql(
                    raw_sql,
                    db_path=self.db_path,
                    allowed_branch=self.allowed_branch,
                )
                elapsed = round((time.perf_counter() - t0) * 1000.0, 2)
                trace = ToolExecutionTrace(
                    tool_name=tool_name,
                    arguments={"sql": raw_sql},
                    status="success",
                    latency_ms=elapsed,
                    row_count=len(rows),
                    sql_query=validation.normalized_sql,
                )
                citation = CopilotCitation(
                    source_type="sql_query",
                    title="Validated Read-Only SQL Query",
                    sql_query=validation.normalized_sql,
                    data_preview=rows[:10],
                )
                return rows, trace, citation

            if tool_name == "get_process_bottlenecks":
                dfg = discover_dfg(db_path=self.db_path)
                payload = {
                    "total_cases": dfg.total_cases,
                    "total_events": dfg.total_events,
                    "bottlenecks": [b.model_dump() for b in dfg.bottleneck_edges],
                    "all_edges_count": len(dfg.edges),
                }
                elapsed = round((time.perf_counter() - t0) * 1000.0, 2)
                trace = ToolExecutionTrace(
                    tool_name=tool_name,
                    arguments=args,
                    status="success",
                    latency_ms=elapsed,
                    row_count=len(dfg.bottleneck_edges),
                )
                citation = CopilotCitation(
                    source_type="process_mining",
                    title="DFG Bottleneck & Performance Spectrum",
                    data_preview=payload["bottlenecks"],
                )
                return payload, trace, citation

            if tool_name == "get_process_variants":
                top_n = int(args.get("top_n", 6))
                variants = [v.model_dump() for v in analyze_variants(db_path=self.db_path, top_n=top_n)]
                elapsed = round((time.perf_counter() - t0) * 1000.0, 2)
                trace = ToolExecutionTrace(
                    tool_name=tool_name,
                    arguments={"top_n": top_n},
                    status="success",
                    latency_ms=elapsed,
                    row_count=len(variants),
                )
                citation = CopilotCitation(
                    source_type="process_mining",
                    title="Top Process Trace Variants",
                    data_preview=variants[:5],
                )
                return variants, trace, citation

            if tool_name == "get_conformance_audit":
                threshold = float(args.get("threshold_eur", 25_000.0))
                report = run_conformance_check(
                    db_path=self.db_path,
                    manager_approval_threshold_eur=threshold,
                )
                if self.allowed_branch:
                    scoped_violations = [
                        v for v in report.violations if v.branch == self.allowed_branch
                    ]
                    report.violations = scoped_violations
                    report.high_severity_exposure_eur = round(
                        sum(v.financial_exposure_eur for v in scoped_violations if v.severity == "high"),
                        2,
                    )
                payload = report.model_dump()
                elapsed = round((time.perf_counter() - t0) * 1000.0, 2)
                trace = ToolExecutionTrace(
                    tool_name=tool_name,
                    arguments={"threshold_eur": threshold, "allowed_branch": self.allowed_branch},
                    status="success",
                    latency_ms=elapsed,
                    row_count=len(report.violations),
                )
                citation = CopilotCitation(
                    source_type="process_mining",
                    title="Enterprise Conformance & Compliance Audit",
                    data_preview={
                        "fitness_score_pct": report.fitness_score_pct,
                        "high_severity_exposure_eur": report.high_severity_exposure_eur,
                        "violations_by_rule": report.violations_by_rule,
                        "top_high_violations": [
                            v.model_dump() for v in report.violations if v.severity == "high"
                        ][:5],
                    },
                )
                return payload, trace, citation

            if tool_name == "get_financial_roi":
                fin = analyze_financial_impact(db_path=self.db_path).model_dump()
                elapsed = round((time.perf_counter() - t0) * 1000.0, 2)
                trace = ToolExecutionTrace(
                    tool_name=tool_name,
                    arguments=args,
                    status="success",
                    latency_ms=elapsed,
                    row_count=len(fin["what_if_scenarios"]),
                )
                citation = CopilotCitation(
                    source_type="process_mining",
                    title="Financial Waste & Annualized ROI Simulation",
                    data_preview=fin,
                )
                return fin, trace, citation

            if tool_name == "get_high_risk_open_loans":
                limit = int(args.get("limit", 10))
                preds = predict_open_cases_risk(
                    db_path=self.db_path,
                    model_path=self.model_path,
                )
                if self.allowed_branch:
                    preds = [p for p in preds if p.branch == self.allowed_branch]
                summary = {
                    "total_open_cases": len(preds),
                    "critical_count": sum(1 for p in preds if p.risk_level == "CRITICAL"),
                    "high_count": sum(1 for p in preds if p.risk_level == "HIGH"),
                    "medium_count": sum(1 for p in preds if p.risk_level == "MEDIUM"),
                    "low_count": sum(1 for p in preds if p.risk_level == "LOW"),
                    "top_risk_cases": [p.model_dump() for p in preds[:limit]],
                }
                elapsed = round((time.perf_counter() - t0) * 1000.0, 2)
                trace = ToolExecutionTrace(
                    tool_name=tool_name,
                    arguments={"limit": limit},
                    status="success",
                    latency_ms=elapsed,
                    row_count=len(preds),
                )
                citation = CopilotCitation(
                    source_type="ml_predictor",
                    title="ML SLA Breach Risk Predictions (In-Flight Loans)",
                    data_preview=summary,
                )
                return summary, trace, citation

            raise ValueError(f"Unknown tool requested: `{tool_name}`")

        except PermissionError as exc:
            elapsed = round((time.perf_counter() - t0) * 1000.0, 2)
            trace = ToolExecutionTrace(
                tool_name=tool_name,
                arguments=args,
                status="blocked",
                latency_ms=elapsed,
                sql_query=args.get("sql"),
                error=str(exc),
            )
            citation = CopilotCitation(
                source_type="security_guard",
                title="SQL Security Guardrail Triggered",
                sql_query=args.get("sql"),
                data_preview={"blocked_reason": str(exc)},
            )
            return None, trace, citation
        except Exception as exc:
            elapsed = round((time.perf_counter() - t0) * 1000.0, 2)
            trace = ToolExecutionTrace(
                tool_name=tool_name,
                arguments=args,
                status="error",
                latency_ms=elapsed,
                sql_query=args.get("sql"),
                error=str(exc),
            )
            return None, trace, None
