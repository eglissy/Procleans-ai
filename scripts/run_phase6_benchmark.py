"""Phase 6 Benchmark: End-to-End IEEE 1849 XES Ingestion & Process Discovery."""

from __future__ import annotations

import csv
import sys
import tempfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from proclens.db.repository import ingest_event_log_csv
from proclens.mining import discover_dfg, parse_xes_file

SAMPLE_XES_PATH = PROJECT_ROOT / "data" / "samples" / "bpi_challenge_sample.xes"


def main() -> None:
    print("=" * 78)
    print(" PROCLENS AI - PHASE 6: IEEE 1849 XES (BPI CHALLENGE) BENCHMARK")
    print("=" * 78)

    events = parse_xes_file(SAMPLE_XES_PATH)
    print(f"[1/3] Parsed IEEE XES file -> {len(events)} events from {SAMPLE_XES_PATH.name}")

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        csv_path = tmp_dir / "bpi_converted.csv"
        db_path = tmp_dir / "bpi_benchmark.db"

        with csv_path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(events[0].keys()))
            writer.writeheader()
            writer.writerows(events)

        stats = ingest_event_log_csv(
            csv_path=csv_path,
            db_path=db_path,
            process_name="BPI Challenge 2012 Sample",
        )
        print(
            f"[2/3] Ingested into relational DB -> "
            f"{stats['cases_ingested']} cases, {stats['events_ingested']} events"
        )

        dfg = discover_dfg(db_path=db_path, min_edge_frequency=1)
        print(
            f"[3/3] Discovered BPI DFG -> {len(dfg.nodes)} activities, "
            f"{len(dfg.edges)} transitions, {len(dfg.bottleneck_edges)} bottleneck(s):"
        )
        for edge in dfg.bottleneck_edges:
            print(
                f"      - {edge.source} -> {edge.target} | "
                f"freq={edge.frequency}, avg={edge.avg_wait_hours}h, p90={edge.p90_wait_hours}h"
            )


if __name__ == "__main__":
    main()
