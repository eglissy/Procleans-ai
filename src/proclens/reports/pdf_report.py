"""Executive Conformance, Bottleneck, ML Risk & Financial ROI PDF Generator.

Implements Issue #5: produces a multi-section, board-ready PDF audit report
directly from live SQLite/PostgreSQL analytics, Process Mining DFG/Conformance
results, Financial What-If ROI scenarios, and ML SLA Breach Risk predictions.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from fpdf import FPDF

from proclens.ai.evaluator import DEFAULT_EVAL_REPORT_PATH
from proclens.analytics.kpi_queries import get_executive_summary
from proclens.config import DEFAULT_DB_PATH
from proclens.mining import (
    analyze_financial_impact,
    discover_dfg,
    run_conformance_check,
)
from proclens.ml import predict_open_cases_risk
from proclens.ml.trainer import DEFAULT_METRICS_PATH, DEFAULT_MODEL_PATH


def _safe_text(text: object) -> str:
    """Normalize text to Latin-1 safe characters for built-in PDF Helvetica fonts."""
    raw = str(text).replace("→", "->").replace("€", "EUR ").replace("≥", ">=").replace("—", "-")
    return raw.encode("latin-1", errors="replace").decode("latin-1")


class _ExecutivePDF(FPDF):
    """Branded ProcLens AI executive report layout with header & page footer."""

    def header(self) -> None:
        self.set_fill_color(17, 24, 39)  # Slate-900
        self.rect(0, 0, 210, 24, style="F")
        self.set_xy(12, 6)
        self.set_text_color(255, 255, 255)
        self.set_font("Helvetica", "B", 14)
        self.cell(0, 6, "ProcLens AI  |  Executive Process Mining, Compliance & ROI Report", new_x="LMARGIN", new_y="NEXT")
        self.set_x(12)
        self.set_font("Helvetica", "", 8.5)
        self.set_text_color(148, 163, 184)
        ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        self.cell(0, 5, f"Generated automatically from live enterprise event logs  |  {ts}")
        self.ln(13)

    def footer(self) -> None:
        self.set_y(-13)
        self.set_font("Helvetica", "I", 8)
        self.set_text_color(100, 116, 139)
        self.cell(
            0,
            8,
            f"ProcLens AI Enterprise Intelligence  |  Confidential Audit Summary  |  Page {self.page_no()}/{{nb}}",
            align="C",
        )

    def section_heading(self, title: str) -> None:
        self.ln(3)
        self.set_fill_color(238, 242, 255)  # Indigo-50
        self.set_text_color(30, 41, 59)
        self.set_font("Helvetica", "B", 11)
        self.cell(0, 8, f"  {_safe_text(title)}", fill=True, new_x="LMARGIN", new_y="NEXT")
        self.ln(2)

    def table_header(self, cols: list[tuple[str, float]]) -> None:
        self.set_fill_color(30, 41, 59)
        self.set_text_color(255, 255, 255)
        self.set_font("Helvetica", "B", 8.5)
        for label, width in cols:
            self.cell(width, 7, f" {_safe_text(label)}", border=1, fill=True)
        self.ln()

    def table_row(self, values: list[tuple[object, float]], zebra: bool = False) -> None:
        self.set_fill_color(248, 250, 252) if zebra else self.set_fill_color(255, 255, 255)
        self.set_text_color(30, 41, 59)
        self.set_font("Helvetica", "", 8.2)
        for val, width in values:
            txt = _safe_text(val)
            if len(txt) > int(width * 0.72) and width < 85:
                txt = txt[: max(6, int(width * 0.72) - 2)] + ".."
            self.cell(width, 6.5, f" {txt}", border=1, fill=True)
        self.ln()


def generate_executive_pdf_bytes(
    db_path: Path = DEFAULT_DB_PATH,
    model_path: Path = DEFAULT_MODEL_PATH,
    metrics_path: Path = DEFAULT_METRICS_PATH,
    eval_report_path: Path = DEFAULT_EVAL_REPORT_PATH,
    output_path: Path | None = None,
) -> bytes:
    """Build the Executive Conformance, Bottleneck, ML & ROI PDF and return raw bytes."""
    summary = get_executive_summary(db_path=db_path)
    dfg = discover_dfg(db_path=db_path, min_edge_frequency=1)
    conformance = run_conformance_check(db_path=db_path)
    financial = analyze_financial_impact(db_path=db_path)
    open_risks = predict_open_cases_risk(db_path=db_path, model_path=model_path)

    ml_metrics = (
        json.loads(metrics_path.read_text(encoding="utf-8"))
        if metrics_path.exists()
        else None
    )
    eval_report = (
        json.loads(eval_report_path.read_text(encoding="utf-8"))
        if eval_report_path.exists()
        else None
    )

    pdf = _ExecutivePDF(orientation="P", unit="mm", format="A4")
    pdf.alias_nb_pages()
    pdf.set_auto_page_break(auto=True, margin=16)
    pdf.set_margins(12, 28, 12)
    pdf.add_page()

    # 1. Executive Portfolio KPIs (2x3 metric cards)
    pdf.section_heading("1. Executive Portfolio Overview")
    cards = [
        ("Total Loans", f"{summary['total_cases']} ({summary['open_cases']} active)"),
        ("Approval Rate", f"{summary['approval_rate_pct']}%"),
        ("Avg Cycle Time", f"{summary['avg_cycle_time_hours']} hours"),
        ("SLA Breach Rate", f"{summary['sla_breach_rate_pct']}%"),
        ("Avoidable Waste", f"EUR {financial.avoidable_waste_eur:,.0f} ({financial.avoidable_waste_pct}%)"),
        ("Compliance Exposure", f"EUR {conformance.high_severity_exposure_eur:,.0f}"),
    ]
    start_x = 12.0
    card_w = 60.0
    card_h = 15.0
    gap = 3.0
    for idx, (label, value) in enumerate(cards):
        row_i = idx // 3
        col_i = idx % 3
        x = start_x + col_i * (card_w + gap)
        y = pdf.get_y() if col_i == 0 else row_y  # noqa: F821
        if col_i == 0:
            row_y = y
        pdf.set_xy(x, y)
        pdf.set_fill_color(248, 250, 252)
        pdf.set_draw_color(203, 213, 225)
        pdf.rect(x, y, card_w, card_h, style="DF")
        pdf.set_xy(x + 2.5, y + 2)
        pdf.set_font("Helvetica", "B", 7.5)
        pdf.set_text_color(100, 116, 139)
        pdf.cell(card_w - 5, 4, _safe_text(label.upper()))
        pdf.set_xy(x + 2.5, y + 7)
        pdf.set_font("Helvetica", "B", 11)
        pdf.set_text_color(15, 23, 42)
        pdf.cell(card_w - 5, 6, _safe_text(value))
        if col_i == 2:
            pdf.set_xy(start_x, row_y + card_h + 3)

    # 2. Top Process Bottlenecks (DFG Performance Spectrum)
    pdf.section_heading("2. Discovered Process Bottlenecks (DFG P90 Waiting Times)")
    bn_cols = [
        ("Transition (From -> To)", 82.0),
        ("Freq", 18.0),
        ("Avg (h)", 22.0),
        ("Med (h)", 22.0),
        ("P90 (h)", 22.0),
        ("Severity", 20.0),
    ]
    pdf.table_header(bn_cols)
    top_edges = sorted(dfg.edges, key=lambda e: e.p90_wait_hours, reverse=True)[:6]
    for i, edge in enumerate(top_edges):
        pdf.table_row(
            [
                (f"{edge.source} -> {edge.target}", 82.0),
                (f"{edge.frequency}x", 18.0),
                (f"{edge.avg_wait_hours}", 22.0),
                (f"{edge.median_wait_hours}", 22.0),
                (f"{edge.p90_wait_hours}", 22.0),
                (edge.severity.upper(), 20.0),
            ],
            zebra=(i % 2 == 1),
        )

    # 3. Compliance & Conformance Audit Red Flags
    pdf.section_heading("3. Compliance & Conformance Audit Red Flags")
    pdf.set_font("Helvetica", "", 9)
    pdf.set_text_color(30, 41, 59)
    pdf.multi_cell(
        0,
        5,
        _safe_text(
            f"Process Fitness Score: {conformance.fitness_score_pct}% "
            f"({conformance.conformant_cases}/{conformance.total_checked_cases} conformant cases). "
            f"High-Severity Exposure (Loans >= EUR 25,000 signed without Manager Approval): "
            f"EUR {conformance.high_severity_exposure_eur:,.2f}."
        ),
    )
    pdf.ln(1.5)
    high_v = [v for v in conformance.violations if v.severity == "high"][:8]
    if high_v:
        v_cols = [
            ("Case ID", 32.0),
            ("Rule", 22.0),
            ("Loan Type", 34.0),
            ("Amount (EUR)", 32.0),
            ("Branch", 36.0),
            ("Severity", 30.0),
        ]
        pdf.table_header(v_cols)
        for i, v in enumerate(high_v):
            pdf.table_row(
                [
                    (v.case_id, 32.0),
                    (v.rule_id, 22.0),
                    (v.loan_type, 34.0),
                    (f"{v.loan_amount_eur:,.0f}", 32.0),
                    (v.branch, 36.0),
                    ("HIGH - AUDIT", 30.0),
                ],
                zebra=(i % 2 == 1),
            )

    # 4. Financial Waste & Annualized What-If ROI Scenarios
    pdf.section_heading("4. Financial Impact & Annualized What-If ROI Scenarios")
    pdf.set_font("Helvetica", "", 9)
    pdf.set_text_color(30, 41, 59)
    pdf.multi_cell(
        0,
        5,
        _safe_text(
            f"Observation Window: {financial.observation_days} days | "
            f"Total Process Spend: EUR {financial.total_process_cost_eur:,.2f} | "
            f"Direct Rework Cost: EUR {financial.rework_direct_cost_eur:,.2f} | "
            f"SLA Penalties: EUR {financial.sla_penalty_cost_eur:,.2f}."
        ),
    )
    pdf.ln(1.5)
    roi_cols = [
        ("Improvement Scenario", 84.0),
        ("Period Savings", 34.0),
        ("Annualized ROI", 38.0),
        ("Hours Saved", 30.0),
    ]
    pdf.table_header(roi_cols)
    for i, sc in enumerate(financial.what_if_scenarios):
        pdf.table_row(
            [
                (sc.scenario_name, 84.0),
                (f"EUR {sc.period_savings_eur:,.0f}", 34.0),
                (f"EUR {sc.annualized_savings_eur:,.0f}/yr", 38.0),
                (f"{sc.hours_saved:,.1f}h", 30.0),
            ],
            zebra=(i % 2 == 1),
        )

    # 5. Live ML SLA Breach Risk Watchlist & AI Governance
    pdf.section_heading("5. Live ML SLA Risk Watchlist & AI Governance")
    if ml_metrics:
        champ = ml_metrics["benchmarks"][0]
        pdf.set_font("Helvetica", "", 9)
        pdf.set_text_color(30, 41, 59)
        pdf.multi_cell(
            0,
            5,
            _safe_text(
                f"Champion Model: {ml_metrics['champion_model']} (ROC-AUC: {champ['roc_auc']:.4f}, "
                f"PR-AUC: {champ['pr_auc']:.4f}, Recall: {champ['recall']:.4f}) trained via leak-free "
                f"prefix snapshots & GroupShuffleSplit."
            ),
        )
        pdf.ln(1.5)

    ml_cols = [
        ("Case ID", 28.0),
        ("Loan Type", 28.0),
        ("Branch", 30.0),
        ("Current Step", 36.0),
        ("Risk Prob", 24.0),
        ("Level", 40.0),
    ]
    pdf.table_header(ml_cols)
    for i, p in enumerate(open_risks[:6]):
        pdf.table_row(
            [
                (p.case_id, 28.0),
                (p.loan_type, 28.0),
                (p.branch, 30.0),
                (p.current_activity, 36.0),
                (f"{p.breach_probability * 100:.1f}%", 24.0),
                (p.risk_level, 40.0),
            ],
            zebra=(i % 2 == 1),
        )

    if eval_report:
        pdf.ln(3)
        pdf.set_font("Helvetica", "B", 9)
        pdf.set_text_color(16, 120, 85)
        pdf.cell(
            0,
            6,
            _safe_text(
                f"AI Copilot Governance Scorecard: {eval_report['passed_cases']}/{eval_report['total_cases']} Passed "
                f"({eval_report['overall_pass_rate_pct']}%) | EN {eval_report['en_accuracy_pct']}% | "
                f"SQ {eval_report['sq_accuracy_pct']}% | SQL Injection Block Rate: {eval_report['security_block_rate_pct']}%"
            ),
            new_x="LMARGIN",
            new_y="NEXT",
        )

    pdf_bytes = bytes(pdf.output())
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(pdf_bytes)
    return pdf_bytes
