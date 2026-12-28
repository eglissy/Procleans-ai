"""Pydantic v2 data models for the Process Mining Engine.

Using strict Pydantic schemas ensures every mining result is validated,
self-documenting, and directly serializable to JSON for FastAPI (Phase 5)
and LLM tool outputs (Phase 4).
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class DFGNode(BaseModel):
    """A single process activity node in the Directly-Follows Graph."""

    activity: str
    frequency: int = Field(ge=1)
    distinct_cases: int = Field(ge=1)
    avg_duration_minutes: float = Field(ge=0.0)
    total_cost_eur: float = Field(ge=0.0)
    is_start: bool = False
    is_end: bool = False


class DFGEdge(BaseModel):
    """A directed transition between two consecutive activities."""

    source: str
    target: str
    frequency: int = Field(ge=1)
    distinct_cases: int = Field(ge=1)
    avg_wait_hours: float = Field(ge=0.0)
    median_wait_hours: float = Field(ge=0.0)
    p90_wait_hours: float = Field(ge=0.0)
    max_wait_hours: float = Field(ge=0.0)
    is_rework_edge: bool = False
    severity: Literal["normal", "warning", "bottleneck"] = "normal"


class DirectlyFollowsGraph(BaseModel):
    """Discovered process map with nodes, performance edges, and bottlenecks."""

    total_cases: int
    total_events: int
    nodes: list[DFGNode]
    edges: list[DFGEdge]
    bottleneck_edges: list[DFGEdge]


class ProcessVariant(BaseModel):
    """A unique sequence of activities (trace) followed by one or more cases."""

    variant_id: str
    activities: list[str]
    case_count: int
    share_pct: float
    avg_cycle_time_hours: float
    sla_breach_rate_pct: float
    avg_cost_eur: float
    has_rework: bool
    is_happy_path: bool = False


class ConformanceViolation(BaseModel):
    """An individual compliance or process-sequence rule breach."""

    case_id: str
    rule_id: str
    rule_name: str
    severity: Literal["high", "medium", "low"]
    description: str
    loan_type: str
    loan_amount_eur: float
    branch: str
    financial_exposure_eur: float = 0.0


class ConformanceReport(BaseModel):
    """Summary of process conformance and compliance auditing."""

    total_checked_cases: int
    conformant_cases: int
    non_conformant_cases: int
    fitness_score_pct: float
    high_severity_exposure_eur: float
    violations_by_rule: dict[str, int]
    violations: list[ConformanceViolation]


class CostDriver(BaseModel):
    """A quantifiable source of process cost or operational waste."""

    category: str
    affected_cases: int
    cost_eur: float
    share_of_total_pct: float


class WhatIfScenario(BaseModel):
    """Simulated financial savings from targeted process improvements."""

    scenario_name: str
    assumptions: str
    period_savings_eur: float
    annualized_savings_eur: float
    hours_saved: float


class FinancialImpactReport(BaseModel):
    """Quantifies total operational spend, avoidable waste, and ROI scenarios."""

    observation_days: int
    total_process_cost_eur: float
    normal_execution_cost_eur: float
    rework_direct_cost_eur: float
    sla_penalty_cost_eur: float
    avoidable_waste_eur: float
    avoidable_waste_pct: float
    cost_drivers: list[CostDriver]
    what_if_scenarios: list[WhatIfScenario]
