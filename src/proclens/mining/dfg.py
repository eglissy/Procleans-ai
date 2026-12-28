"""Process Discovery Engine: Directly-Follows Graph (DFG) & Bottleneck Detection.

Discovers the actual end-to-end process map directly from event logs stored in
the database, computes waiting-time distributions (mean, median, p90, max) for
every transition, flags bottlenecks and rework loops, and exports Mermaid diagrams.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from pathlib import Path

import numpy as np

from proclens.config import DEFAULT_DB_PATH
from proclens.db.repository import run_query
from proclens.mining.models import DFGEdge, DFGNode, DirectlyFollowsGraph

# Thresholds used to classify edge waiting-time severity
BOTTLENECK_AVG_HOURS = 20.0
BOTTLENECK_P90_HOURS = 40.0
WARNING_AVG_HOURS = 10.0
WARNING_P90_HOURS = 24.0


def _classify_severity(avg_wait: float, p90_wait: float) -> str:
    if avg_wait >= BOTTLENECK_AVG_HOURS or p90_wait >= BOTTLENECK_P90_HOURS:
        return "bottleneck"
    if avg_wait >= WARNING_AVG_HOURS or p90_wait >= WARNING_P90_HOURS:
        return "warning"
    return "normal"


def discover_dfg(
    db_path: Path = DEFAULT_DB_PATH,
    min_edge_frequency: int = 1,
) -> DirectlyFollowsGraph:
    """Discover a Directly-Follows Graph (DFG) with performance & bottleneck stats."""
    events = run_query(
        """
        SELECT
            e.case_id,
            e.activity,
            e.timestamp,
            e.duration_minutes,
            e.event_cost_eur,
            e.is_rework
        FROM events e
        ORDER BY e.case_id, e.timestamp, e.event_id
        """,
        db_path=db_path,
    )

    traces: dict[str, list[dict]] = defaultdict(list)
    for ev in events:
        traces[ev["case_id"]].append(ev)

    # Node accumulators
    node_freq: dict[str, int] = defaultdict(int)
    node_cases: dict[str, set[str]] = defaultdict(set)
    node_durations: dict[str, list[int]] = defaultdict(list)
    node_costs: dict[str, float] = defaultdict(float)
    start_activities: set[str] = set()
    end_activities: set[str] = set()

    # Edge accumulators: (source, target) -> stats
    edge_waits: dict[tuple[str, str], list[float]] = defaultdict(list)
    edge_cases: dict[tuple[str, str], set[str]] = defaultdict(set)
    edge_rework_hits: dict[tuple[str, str], int] = defaultdict(int)

    for case_id, trace in traces.items():
        start_activities.add(trace[0]["activity"])
        end_activities.add(trace[-1]["activity"])

        parsed_times = [
            datetime.strptime(ev["timestamp"], "%Y-%m-%d %H:%M:%S")
            for ev in trace
        ]

        for idx, ev in enumerate(trace):
            act = ev["activity"]
            node_freq[act] += 1
            node_cases[act].add(case_id)
            node_durations[act].append(int(ev["duration_minutes"]))
            node_costs[act] += float(ev["event_cost_eur"])

            if idx + 1 < len(trace):
                nxt = trace[idx + 1]
                pair = (act, nxt["activity"])
                wait_hours = max(
                    0.0,
                    (parsed_times[idx + 1] - parsed_times[idx]).total_seconds() / 3600.0,
                )
                edge_waits[pair].append(wait_hours)
                edge_cases[pair].add(case_id)
                if int(ev["is_rework"]) == 1 or int(nxt["is_rework"]) == 1:
                    edge_rework_hits[pair] += 1

    nodes = [
        DFGNode(
            activity=act,
            frequency=node_freq[act],
            distinct_cases=len(node_cases[act]),
            avg_duration_minutes=round(float(np.mean(node_durations[act])), 1),
            total_cost_eur=round(node_costs[act], 2),
            is_start=act in start_activities,
            is_end=act in end_activities,
        )
        for act in sorted(node_freq.keys(), key=lambda a: node_freq[a], reverse=True)
    ]

    edges: list[DFGEdge] = []
    for (src, tgt), waits in edge_waits.items():
        freq = len(waits)
        if freq < min_edge_frequency:
            continue
        arr = np.array(waits, dtype=float)
        avg_w = round(float(np.mean(arr)), 2)
        med_w = round(float(np.median(arr)), 2)
        p90_w = round(float(np.percentile(arr, 90)), 2)
        max_w = round(float(np.max(arr)), 2)

        is_rework = (
            edge_rework_hits[(src, tgt)] > 0
            or src == "Request Missing Documents"
            or tgt == "Request Missing Documents"
        )
        severity = _classify_severity(avg_w, p90_w)

        edges.append(
            DFGEdge(
                source=src,
                target=tgt,
                frequency=freq,
                distinct_cases=len(edge_cases[(src, tgt)]),
                avg_wait_hours=avg_w,
                median_wait_hours=med_w,
                p90_wait_hours=p90_w,
                max_wait_hours=max_w,
                is_rework_edge=is_rework,
                severity=severity,
            )
        )

    edges.sort(key=lambda e: e.frequency, reverse=True)
    bottlenecks = sorted(
        [e for e in edges if e.severity == "bottleneck"],
        key=lambda e: e.p90_wait_hours,
        reverse=True,
    )

    return DirectlyFollowsGraph(
        total_cases=len(traces),
        total_events=len(events),
        nodes=nodes,
        edges=edges,
        bottleneck_edges=bottlenecks,
    )


def export_dfg_to_mermaid(
    dfg: DirectlyFollowsGraph,
    min_edge_frequency: int = 5,
) -> str:
    """Render a discovered DFG as a color-coded Mermaid flowchart."""
    node_ids: dict[str, str] = {}
    lines: list[str] = ["flowchart TD"]

    for idx, node in enumerate(dfg.nodes, start=1):
        nid = f"N{idx}"
        node_ids[node.activity] = nid
        label = f"{node.activity} ({node.frequency}x)"
        if node.is_start:
            lines.append(f'    {nid}(["{label}"])')
        elif node.is_end:
            lines.append(f'    {nid}[["{label}"]]')
        else:
            lines.append(f'    {nid}["{label}"]')

    edge_idx = 0
    red_links: list[int] = []
    orange_links: list[int] = []

    for edge in dfg.edges:
        if edge.frequency < min_edge_frequency:
            continue
        src_id = node_ids[edge.source]
        tgt_id = node_ids[edge.target]
        tag = "REWORK | " if edge.is_rework_edge else ""
        edge_label = f"{tag}{edge.frequency}x | avg {edge.avg_wait_hours}h | p90 {edge.p90_wait_hours}h"
        lines.append(f'    {src_id} -->|"{edge_label}"| {tgt_id}')

        if edge.severity == "bottleneck":
            red_links.append(edge_idx)
        elif edge.severity == "warning":
            orange_links.append(edge_idx)
        edge_idx += 1

    for idx in red_links:
        lines.append(f"    linkStyle {idx} stroke:#d93025,stroke-width:3px,color:#d93025")
    for idx in orange_links:
        lines.append(f"    linkStyle {idx} stroke:#e37400,stroke-width:2px,color:#e37400")

    return "\n".join(lines)
