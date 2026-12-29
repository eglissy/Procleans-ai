"""Case-by-Case Counterfactual What-If Process Simulator.

Replays every completed historical loan trace from the database under
configurable operational policy levers:
  - `rework_reduction_pct`: fraction of Branch/Partner missing-doc rework loops eliminated.
  - `risk_wait_reduction_pct`: reduction in Risk Assessment queue waiting hours.
  - `manager_threshold_eur`: new loan amount threshold requiring Manager Approval.

Outputs exact before-vs-after cycle time, SLA breach rate, operational cost,
and annualized EUR savings computed directly across individual traces.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from pathlib import Path

from pydantic import BaseModel, Field

from proclens.config import DEFAULT_DB_PATH, SLA_BREACH_PENALTY_EUR
from proclens.db.repository import run_query


class SimulationParams(BaseModel):
    rework_reduction_pct: float = Field(default=50.0, ge=0.0, le=95.0)
    risk_wait_reduction_pct: float = Field(default=35.0, ge=0.0, le=80.0)
    manager_threshold_eur: float = Field(default=25_000.0, ge=10_000.0, le=100_000.0)


class SimulationSnapshot(BaseModel):
    avg_cycle_time_hours: float
    sla_breach_count: int
    sla_breach_rate_pct: float
    total_cost_eur: float
    avoidable_waste_eur: float


class CounterfactualSimulationResult(BaseModel):
    params: SimulationParams
    completed_cases_simulated: int
    observation_days: int
    baseline: SimulationSnapshot
    simulated: SimulationSnapshot
    cycle_time_delta_hours: float
    sla_breaches_prevented: int
    period_savings_eur: float
    annualized_savings_eur: float
    total_hours_saved: float
    high_value_approvals_reclassified: int


def run_counterfactual_simulation(
    params: SimulationParams,
    db_path: Path = DEFAULT_DB_PATH,
) -> CounterfactualSimulationResult:
    """Replay every completed case trace under the proposed policy parameters."""
    rows = run_query(
        """
        SELECT
            c.case_id,
            c.loan_amount_eur,
            c.channel,
            c.sla_target_hours,
            c.cycle_time_hours,
            c.sla_breached,
            c.estimated_cost_eur,
            c.started_at,
            e.activity,
            e.timestamp,
            e.event_cost_eur,
            e.is_rework
        FROM cases c
        JOIN events e ON e.case_id = c.case_id
        WHERE c.status = 'COMPLETED'
        ORDER BY c.case_id, e.timestamp, e.event_id
        """,
        db_path=db_path,
    )

    traces: dict[str, list[dict]] = defaultdict(list)
    meta: dict[str, dict] = {}
    timestamps_all: list[datetime] = []

    for r in rows:
        cid = r["case_id"]
        traces[cid].append(r)
        if cid not in meta:
            meta[cid] = r
            timestamps_all.append(datetime.strptime(r["started_at"], "%Y-%m-%d %H:%M:%S"))

    if not traces:
        empty = SimulationSnapshot(
            avg_cycle_time_hours=0.0,
            sla_breach_count=0,
            sla_breach_rate_pct=0.0,
            total_cost_eur=0.0,
            avoidable_waste_eur=0.0,
        )
        return CounterfactualSimulationResult(
            params=params,
            completed_cases_simulated=0,
            observation_days=1,
            baseline=empty,
            simulated=empty,
            cycle_time_delta_hours=0.0,
            sla_breaches_prevented=0,
            period_savings_eur=0.0,
            annualized_savings_eur=0.0,
            total_hours_saved=0.0,
            high_value_approvals_reclassified=0,
        )

    obs_days = max(1, (max(timestamps_all) - min(timestamps_all)).days)
    annual_factor = 365.0 / obs_days

    rework_factor = params.rework_reduction_pct / 100.0
    risk_factor = params.risk_wait_reduction_pct / 100.0

    base_cycles: list[float] = []
    sim_cycles: list[float] = []
    base_breaches = 0
    sim_breaches = 0
    base_cost_total = 0.0
    sim_cost_total = 0.0
    base_waste = 0.0
    sim_waste = 0.0
    total_hours_saved = 0.0
    reclassified_approvals = 0

    for cid, events in traces.items():
        m = meta[cid]
        sla_target = float(m["sla_target_hours"])
        amount = float(m["loan_amount_eur"])
        channel = str(m["channel"])

        base_cycle = float(m["cycle_time_hours"] or 0.0)
        base_breach = int(m["sla_breached"])
        base_cost = float(m["estimated_cost_eur"])

        base_rework_cost = sum(float(e["event_cost_eur"]) for e in events if int(e["is_rework"]) == 1)
        base_normal_cost = sum(float(e["event_cost_eur"]) for e in events if int(e["is_rework"]) == 0)

        times = [datetime.strptime(e["timestamp"], "%Y-%m-%d %H:%M:%S") for e in events]

        # Reconstruct simulated cycle time & cost edge-by-edge
        sim_cycle = 0.0
        sim_rework_cost = base_rework_cost
        sim_normal_cost = base_normal_cost

        for i in range(len(events) - 1):
            curr_ev = events[i]
            next_ev = events[i + 1]
            dt_hours = max(0.0, (times[i + 1] - times[i]).total_seconds() / 3600.0)

            # Lever 1: Rework wait & cost reduction on Branch/Partner channels
            if (
                channel in ("Branch", "Partner")
                and (int(curr_ev["is_rework"]) == 1 or int(next_ev["is_rework"]) == 1)
            ):
                dt_hours *= 1.0 - rework_factor

            # Lever 2: Risk Assessment queue wait reduction
            elif next_ev["activity"] == "Risk Assessment":
                dt_hours *= 1.0 - risk_factor

            # Lever 3: Manager Approval threshold raised -> skip queue for loans now below threshold
            elif (
                next_ev["activity"] == "Manager Approval"
                and amount < params.manager_threshold_eur
            ):
                dt_hours = 0.0
                sim_normal_cost -= float(next_ev["event_cost_eur"])
                reclassified_approvals += 1

            sim_cycle += dt_hours

        if channel in ("Branch", "Partner"):
            sim_rework_cost = base_rework_cost * (1.0 - rework_factor)

        sim_breach = 1 if sim_cycle > sla_target else 0
        sim_penalty = SLA_BREACH_PENALTY_EUR if sim_breach else 0.0
        base_penalty = SLA_BREACH_PENALTY_EUR if base_breach else 0.0
        sim_cost = max(0.0, sim_normal_cost) + sim_rework_cost + sim_penalty

        base_cycles.append(base_cycle)
        sim_cycles.append(sim_cycle)
        base_breaches += base_breach
        sim_breaches += sim_breach
        base_cost_total += base_cost
        sim_cost_total += sim_cost
        base_waste += base_rework_cost + base_penalty
        sim_waste += sim_rework_cost + sim_penalty
        total_hours_saved += max(0.0, base_cycle - sim_cycle)

    n = len(traces)
    base_avg_cycle = round(sum(base_cycles) / n, 2)
    sim_avg_cycle = round(sum(sim_cycles) / n, 2)
    period_savings = round(base_cost_total - sim_cost_total, 2)

    return CounterfactualSimulationResult(
        params=params,
        completed_cases_simulated=n,
        observation_days=obs_days,
        baseline=SimulationSnapshot(
            avg_cycle_time_hours=base_avg_cycle,
            sla_breach_count=base_breaches,
            sla_breach_rate_pct=round(100.0 * base_breaches / n, 1),
            total_cost_eur=round(base_cost_total, 2),
            avoidable_waste_eur=round(base_waste, 2),
        ),
        simulated=SimulationSnapshot(
            avg_cycle_time_hours=sim_avg_cycle,
            sla_breach_count=sim_breaches,
            sla_breach_rate_pct=round(100.0 * sim_breaches / n, 1),
            total_cost_eur=round(sim_cost_total, 2),
            avoidable_waste_eur=round(sim_waste, 2),
        ),
        cycle_time_delta_hours=round(sim_avg_cycle - base_avg_cycle, 2),
        sla_breaches_prevented=base_breaches - sim_breaches,
        period_savings_eur=period_savings,
        annualized_savings_eur=round(period_savings * annual_factor, 2),
        total_hours_saved=round(total_hours_saved, 1),
        high_value_approvals_reclassified=reclassified_approvals,
    )
