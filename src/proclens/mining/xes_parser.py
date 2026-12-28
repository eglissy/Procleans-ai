"""IEEE 1849 XES (.xes) Standard Event-Log Parser.

Allows ProcLens AI to import real-world Process Mining benchmark datasets
(such as BPI Challenge banking logs) in addition to CSV event logs.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path


def _strip_ns(tag: str) -> str:
    """Remove XML namespace prefix `{http://...}` if present."""
    return tag.split("}", 1)[-1] if "}" in tag else tag


def _parse_iso_timestamp(raw: str) -> str:
    """Normalize ISO-8601 XES timestamps to `YYYY-MM-DD HH:MM:SS`."""
    cleaned = raw.strip().replace("Z", "+00:00")
    dt = datetime.fromisoformat(cleaned)
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def parse_xes_file(xes_path: Path) -> list[dict[str, object]]:
    """Parse an IEEE XES XML event log into normalized ProcLens event dicts."""
    tree = ET.parse(xes_path)
    root = tree.getroot()

    normalized_events: list[dict[str, object]] = []

    for trace_elem in root:
        if _strip_ns(trace_elem.tag) != "trace":
            continue

        trace_attrs: dict[str, str] = {}
        event_elems: list[ET.Element] = []

        for child in trace_elem:
            tag = _strip_ns(child.tag)
            if tag == "event":
                event_elems.append(child)
            elif "key" in child.attrib and "value" in child.attrib:
                trace_attrs[child.attrib["key"]] = child.attrib["value"]

        case_id = trace_attrs.get("concept:name", f"CASE-{len(normalized_events) + 1}")
        loan_amount = float(trace_attrs.get("AMOUNT_REQ", trace_attrs.get("loan_amount_eur", 10000.0)))
        loan_type = trace_attrs.get("loan_type", "Personal")
        channel = trace_attrs.get("channel", "Online")
        branch = trace_attrs.get("branch", "Digital Hub")
        segment = trace_attrs.get("customer_segment", "Retail")

        for ev in event_elems:
            ev_attrs: dict[str, str] = {}
            for attr in ev:
                if "key" in attr.attrib and "value" in attr.attrib:
                    ev_attrs[attr.attrib["key"]] = attr.attrib["value"]

            activity = ev_attrs.get("concept:name")
            raw_ts = ev_attrs.get("time:timestamp")
            if not activity or not raw_ts:
                continue

            normalized_events.append(
                {
                    "case_id": case_id,
                    "activity": activity,
                    "timestamp": _parse_iso_timestamp(raw_ts),
                    "department": ev_attrs.get("org:group", "Operations"),
                    "resource": ev_attrs.get("org:resource", "UNKNOWN"),
                    "duration_minutes": int(float(ev_attrs.get("duration_minutes", 15))),
                    "event_cost_eur": float(ev_attrs.get("event_cost_eur", 15.0)),
                    "is_rework": int(ev_attrs.get("is_rework", 0)),
                    "loan_type": loan_type,
                    "loan_amount_eur": loan_amount,
                    "channel": channel,
                    "branch": branch,
                    "customer_segment": segment,
                }
            )

    return normalized_events
