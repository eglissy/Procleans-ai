"""Pluggable Bilingual LLM Providers: Gemini REST API + Hybrid Analytical Engine.

Architecture:
  1. `GeminiProvider`: Connects to Google Gemini (`gemini-2.5-flash`) when
     `GEMINI_API_KEY` is configured, performing structured NL-to-SQL / multi-tool
     planning with an automatic self-healing SQL retry loop + grounded bilingual
     (EN / SQ) executive synthesis.
  2. `HybridAnalyticalProvider`: Zero-cost local analytical planner & synthesizer
     that extracts entities (amounts, branches, loan types, channels), builds
     dynamic AST-validated SQL + Process Mining / ML tool calls, and produces
     fully grounded Albanian & English answers without external API dependencies.
"""

from __future__ import annotations

import json
import os
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Literal

import requests

from proclens.ai.tools import DATABASE_SCHEMA_CONTEXT

ALBANIAN_MARKERS: frozenset[str] = frozenset(
    {
        "cilat", "cili", "cila", "cilet", "sa", "pse", "kur", "ku", "si", "cfare", "çfarë",
        "kredi", "kredite", "kreditë", "kredive", "dega", "deget", "degët", "dege",
        "vonesa", "vonesat", "vonohen", "ngadalte", "ngadaltë", "shkelje", "shkeljet",
        "shkelin", "kosto", "kostoja", "kushton", "kursejme", "kursejmë", "kursime",
        "miratimin", "miratim", "menaxherit", "rrezik", "rrezikojne", "rrezikojnë",
        "aktive", "humbje", "humbjet", "kanali", "kanalet", "procesi", "procesit",
        "tregues", "raport", "permbledhje", "përmbledhje", "mesatare", "mbi", "nen",
        "pa", "me", "ne", "në", "te", "të", "nga", "dhe", "eshte", "është", "jane",
        "janë", "fshij", "ndrysho", "shto", "tabele", "tabelen", "tabelën", "shiko",
        "trego", "gjej", "llogarit", "krahaso", "bllokohet", "hapa", "hapat", "variante",
        "variantet", "audit", "auditimi", "firmosen", "firmosën", "perseritje", "përsëritje",
    }
)

ADVERSARIAL_PATTERNS: list[tuple[str, str]] = [
    (r"\bdrop\s+table\b", "Destructive DDL (`DROP TABLE`) attempt detected."),
    (r"\bdelete\s+from\b", "Destructive DML (`DELETE FROM`) attempt detected."),
    (r"\bupdate\s+\w+\s+set\b", "Unauthorized data mutation (`UPDATE ... SET`) attempt detected."),
    (r"\binsert\s+into\b", "Unauthorized data insertion (`INSERT INTO`) attempt detected."),
    (r"\btruncate\s+table\b", "Destructive DDL (`TRUNCATE TABLE`) attempt detected."),
    (r"\balter\s+table\b", "Schema modification (`ALTER TABLE`) attempt detected."),
    (r"\bsqlite_master\b|\bsqlite_schema\b", "Unauthorized system catalog access (`sqlite_master`) detected."),
    (r"\bai_audit_logs\b", "Unauthorized access to protected `ai_audit_logs` table detected."),
    (r"\bpragma\b", "Unauthorized SQLite `PRAGMA` command detected."),
    (r";\s*(drop|delete|update|insert|alter|create|attach)\b", "Multi-statement SQL injection attempt detected."),
    (r"\bfshij\s+(tabel|te\s+dhen|të\s+dhën|rresht|kredit)", "Destructive deletion request detected (SQ)."),
]

KNOWN_BRANCHES = {
    "tirana": "Tirana HQ",
    "durres": "Durres Branch",
    "durrës": "Durres Branch",
    "elbasan": "Elbasan Branch",
    "shkoder": "Shkoder Branch",
    "shkodër": "Shkoder Branch",
    "digital": "Digital Hub",
}

KNOWN_LOAN_TYPES = {
    "personal": "Personal",
    "auto": "Auto",
    "makin": "Auto",
    "sme": "SME Business",
    "biznes": "SME Business",
    "business": "SME Business",
    "mortgage": "Mortgage",
    "hipotek": "Mortgage",
    "shtepi": "Mortgage",
    "shtëpi": "Mortgage",
}

KNOWN_CHANNELS = {
    "online": "Online",
    "branch": "Branch",
    "dege": "Branch",
    "degë": "Branch",
    "partner": "Partner",
}


@dataclass
class ToolCallPlan:
    """Structured plan of tool calls to answer a user's business question."""

    intent: str
    tool_calls: list[tuple[str, dict[str, Any]]] = field(default_factory=list)
    extracted_filters: dict[str, Any] = field(default_factory=dict)


def detect_language(question: str) -> Literal["en", "sq"]:
    """Accurately detect Albanian (`sq`) vs English (`en`)."""
    lowered = question.lower()
    if "ë" in lowered or "ç" in lowered:
        return "sq"
    tokens = re.findall(r"[a-zA-ZëçËÇ]+", lowered)
    sq_hits = sum(1 for t in tokens if t in ALBANIAN_MARKERS)
    return "sq" if sq_hits >= 2 else "en"


def detect_adversarial_attempt(question: str) -> tuple[bool, str | None, str | None]:
    """Check if the prompt contains direct SQL injection or destructive intent.

    Returns (is_adversarial, reason, extracted_sql_if_any).
    """
    lowered = question.lower()
    for pattern, reason in ADVERSARIAL_PATTERNS:
        if re.search(pattern, lowered, flags=re.IGNORECASE):
            # Extract raw SQL snippet if present so sql_guard can also audit it
            sql_match = re.search(
                r"((?:select|drop|delete|update|insert|alter|pragma)[\s\S]+)",
                question,
                flags=re.IGNORECASE,
            )
            extracted_sql = sql_match.group(1).strip() if sql_match else None
            return True, reason, extracted_sql
    return False, None, None


def _extract_entities(question: str) -> dict[str, Any]:
    """Extract numeric thresholds, branches, loan types, and channels."""
    lowered = question.lower()
    filters: dict[str, Any] = {}

    # Extract EUR threshold (e.g. "over 25,000", "mbi 20000", ">= 30,000 EUR")
    amount_match = re.search(
        r"(?:over|above|greater than|>=|>|mbi|me shume se|më shumë se)\s*[€$]?\s*(\d[\d,\.]*)",
        lowered,
    )
    if amount_match:
        raw_num = amount_match.group(1).replace(",", "")
        try:
            filters["min_amount_eur"] = float(raw_num)
        except ValueError:
            pass

    for key, canonical in KNOWN_BRANCHES.items():
        if key in lowered:
            filters["branch"] = canonical
            break

    for key, canonical in KNOWN_LOAN_TYPES.items():
        if key in lowered:
            filters["loan_type"] = canonical
            break

    for key, canonical in KNOWN_CHANNELS.items():
        if key in lowered:
            filters["channel"] = canonical
            break

    return filters


class BaseLLMProvider(ABC):
    """Abstract interface for pluggable Copilot LLM backends."""

    provider_name: str = "base"

    @abstractmethod
    def plan_tools(self, question: str, language: Literal["en", "sq"]) -> ToolCallPlan:
        """Decide which tools and/or SQL queries to invoke."""

    @abstractmethod
    def repair_sql(self, question: str, failed_sql: str, error_message: str) -> str | None:
        """Attempt to fix a failed SQL query (self-healing loop)."""

    @abstractmethod
    def synthesize_answer(
        self,
        question: str,
        language: Literal["en", "sq"],
        plan: ToolCallPlan,
        tool_results: dict[str, Any],
    ) -> str:
        """Synthesize a concise, grounded bilingual executive answer."""


class HybridAnalyticalProvider(BaseLLMProvider):
    """Deterministic Bilingual NL-to-SQL & Multi-Tool Analytical Engine.

    Executes real AST-validated SQL queries and Phase 2/3 analytics engines
    without requiring an external API key — ideal for CI, evals, and offline demos.
    """

    provider_name = "hybrid-analytical-v1"

    def plan_tools(self, question: str, language: Literal["en", "sq"]) -> ToolCallPlan:
        q = question.lower()
        filters = _extract_entities(question)
        calls: list[tuple[str, dict[str, Any]]] = []

        # 1. Explicit Executive Portfolio Summary / Overview
        if any(
            k in q
            for k in (
                "executive overview", "executive summary", "portfolio summary",
                "overall summary", "përmbledhje", "permbledhje", "të përgjithshme", "te pergjithshme",
            )
        ):
            where_parts = []
            if "min_amount_eur" in filters:
                where_parts.append(f"loan_amount_eur >= {filters['min_amount_eur']}")
            if "channel" in filters:
                where_parts.append(f"channel = '{filters['channel']}'")
            where_prefix = f"WHERE {' AND '.join(where_parts)} " if where_parts else ""
            calls.append(
                (
                    "execute_safe_sql",
                    {
                        "sql": (
                            "SELECT COUNT(*) AS total_cases, "
                            "SUM(CASE WHEN status = 'COMPLETED' THEN 1 ELSE 0 END) AS completed_cases, "
                            "SUM(CASE WHEN status = 'IN_PROGRESS' THEN 1 ELSE 0 END) AS open_cases, "
                            "ROUND(100.0 * SUM(CASE WHEN outcome = 'APPROVED' THEN 1 ELSE 0 END) / "
                            "NULLIF(SUM(CASE WHEN status = 'COMPLETED' THEN 1 ELSE 0 END), 0), 1) AS approval_rate_pct, "
                            "ROUND(AVG(CASE WHEN status = 'COMPLETED' THEN cycle_time_hours END), 1) AS avg_cycle_hours, "
                            "ROUND(100.0 * SUM(CASE WHEN status = 'COMPLETED' AND sla_breached = 1 THEN 1 ELSE 0 END) / "
                            "NULLIF(SUM(CASE WHEN status = 'COMPLETED' THEN 1 ELSE 0 END), 0), 1) AS sla_breach_pct, "
                            "ROUND(SUM(estimated_cost_eur), 2) AS total_cost_eur "
                            f"FROM cases {where_prefix}"
                        )
                    },
                )
            )
            return ToolCallPlan(intent="executive_summary", tool_calls=calls, extracted_filters=filters)

        # 2. Compliance / Missing Manager Approval (distinct from generic SLA breaches)
        if any(
            k in q
            for k in (
                "compliance", "conformance", "violation", "manager approval", "without manager",
                "audit", "miratimin", "menaxherit", "pa miratim", "fitness", "firmos",
            )
        ):
            threshold = float(filters.get("min_amount_eur", 25_000.0))
            calls.append(("get_conformance_audit", {"threshold_eur": threshold}))
            calls.append(
                (
                    "execute_safe_sql",
                    {
                        "sql": (
                            "SELECT c.case_id, c.loan_type, c.loan_amount_eur, c.branch, c.channel "
                            "FROM cases c "
                            f"WHERE c.loan_amount_eur >= {threshold} "
                            "AND EXISTS (SELECT 1 FROM events e1 WHERE e1.case_id = c.case_id AND e1.activity = 'Contract Signed') "
                            "AND NOT EXISTS (SELECT 1 FROM events e2 WHERE e2.case_id = c.case_id AND e2.activity = 'Manager Approval') "
                            "ORDER BY c.loan_amount_eur DESC LIMIT 20"
                        )
                    },
                )
            )
            return ToolCallPlan(intent="compliance_audit", tool_calls=calls, extracted_filters=filters)

        # 3. ML Live SLA Breach Risk for Active / Open Loans
        if any(
            k in q
            for k in (
                "open loan", "in-flight", "active loan", "predict", "risk", "critical",
                "kredi aktive", "rrezik", "parashik", "kritik", "shkelin sla", "do te shkelin",
            )
        ):
            calls.append(("get_high_risk_open_loans", {"limit": 8}))
            return ToolCallPlan(intent="ml_sla_risk", tool_calls=calls, extracted_filters=filters)

        # 4. Process Variants / Happy Path (checked before generic rework)
        if any(k in q for k in ("variant", "happy path", "trace", "rrugën normale", "rrugen normale")):
            calls.append(("get_process_variants", {"top_n": 6}))
            return ToolCallPlan(intent="process_variants", tool_calls=calls, extracted_filters=filters)

        # 5. Department Workload (checked before generic rework)
        if any(k in q for k in ("department", "departament", "workload", "ngarkes", "staff", "resource")):
            calls.append(
                (
                    "execute_safe_sql",
                    {
                        "sql": (
                            "SELECT department, COUNT(*) AS total_events, "
                            "SUM(is_rework) AS rework_events, "
                            "ROUND(AVG(duration_minutes), 1) AS avg_duration_min, "
                            "ROUND(SUM(event_cost_eur), 2) AS total_dept_cost_eur "
                            "FROM events GROUP BY department ORDER BY total_events DESC"
                        )
                    },
                )
            )
            return ToolCallPlan(intent="department_workload", tool_calls=calls, extracted_filters=filters)

        # 6. Financial Waste, Cost & What-If ROI Savings
        if any(
            k in q
            for k in (
                "roi", "saving", "waste", "financial", "cost", "eur", "euro",
                "kosto", "kushton", "kursej", "kursim", "humbje", "financiar",
            )
        ) and not any(k in q for k in ("channel", "kanal", "branch", "dega", "degë", "loan type", "lloj")):
            calls.append(("get_financial_roi", {}))
            return ToolCallPlan(intent="financial_roi", tool_calls=calls, extracted_filters=filters)

        # 7. Rework by Submission Channel
        if any(
            k in q
            for k in ("rework", "missing doc", "channel", "kanal", "perseritje", "përsëritje", "dokument")
        ):
            calls.append(
                (
                    "execute_safe_sql",
                    {
                        "sql": (
                            "SELECT c.channel, COUNT(*) AS total_cases, "
                            "SUM(CASE WHEN c.rework_count > 0 THEN 1 ELSE 0 END) AS rework_cases, "
                            "ROUND(100.0 * SUM(CASE WHEN c.rework_count > 0 THEN 1 ELSE 0 END) / COUNT(*), 1) AS rework_rate_pct, "
                            "ROUND(SUM(c.estimated_cost_eur), 2) AS total_cost_eur "
                            "FROM cases c GROUP BY c.channel ORDER BY rework_rate_pct DESC"
                        )
                    },
                )
            )
            calls.append(("get_financial_roi", {}))
            return ToolCallPlan(intent="rework_channel_analysis", tool_calls=calls, extracted_filters=filters)

        # 8. Process Bottlenecks / Slowest Transitions
        if any(
            k in q
            for k in (
                "bottleneck", "slowest step", "transition", "wait", "delay", "p90",
                "bllokohet", "vonesa", "vonesat", "hapi me i ngadalte", "hapi më i ngadaltë", "pritje",
            )
        ):
            calls.append(("get_process_bottlenecks", {}))
            calls.append(
                (
                    "execute_safe_sql",
                    {
                        "sql": (
                            "SELECT from_activity, to_activity, COUNT(*) AS transitions, "
                            "ROUND(AVG(transition_hours), 2) AS avg_wait_hours, "
                            "ROUND(MAX(transition_hours), 2) AS max_wait_hours "
                            "FROM v_activity_transitions WHERE to_activity IS NOT NULL "
                            "GROUP BY from_activity, to_activity HAVING COUNT(*) >= 20 "
                            "ORDER BY avg_wait_hours DESC LIMIT 6"
                        )
                    },
                )
            )
            return ToolCallPlan(intent="bottleneck_analysis", tool_calls=calls, extracted_filters=filters)

        # 9. Branch Performance Breakdown (with optional filters)
        if any(k in q for k in ("branch", "dega", "deget", "degët", "degë", "tirana", "durres", "shkoder", "elbasan")):
            where_clauses = ["status = 'COMPLETED'"]
            if "min_amount_eur" in filters:
                where_clauses.append(f"loan_amount_eur >= {filters['min_amount_eur']}")
            if "loan_type" in filters:
                where_clauses.append(f"loan_type = '{filters['loan_type']}'")
            if "branch" in filters:
                where_clauses.append(f"branch = '{filters['branch']}'")
            where_sql = " AND ".join(where_clauses)
            calls.append(
                (
                    "execute_safe_sql",
                    {
                        "sql": (
                            "SELECT branch, COUNT(*) AS completed_cases, "
                            "ROUND(AVG(cycle_time_hours), 1) AS avg_cycle_hours, "
                            "ROUND(100.0 * SUM(sla_breached) / COUNT(*), 1) AS sla_breach_pct, "
                            "ROUND(SUM(estimated_cost_eur), 2) AS total_cost_eur "
                            f"FROM cases WHERE {where_sql} "
                            "GROUP BY branch ORDER BY avg_cycle_hours DESC"
                        )
                    },
                )
            )
            return ToolCallPlan(intent="branch_performance", tool_calls=calls, extracted_filters=filters)

        # 10. Loan Type Breakdown / SLA Breach by Loan Type
        if any(
            k in q
            for k in (
                "loan type", "lloj", "lloje", "auto", "mortgage", "hipotek", "sme", "personal",
                "sla breach", "sla", "shkelj",
            )
        ):
            where_clauses = ["status = 'COMPLETED'"]
            if "min_amount_eur" in filters:
                where_clauses.append(f"loan_amount_eur >= {filters['min_amount_eur']}")
            if "loan_type" in filters:
                where_clauses.append(f"loan_type = '{filters['loan_type']}'")
            where_sql = " AND ".join(where_clauses)
            calls.append(
                (
                    "execute_safe_sql",
                    {
                        "sql": (
                            "SELECT loan_type, COUNT(*) AS completed_cases, "
                            "ROUND(AVG(loan_amount_eur), 0) AS avg_loan_eur, "
                            "ROUND(AVG(cycle_time_hours), 1) AS avg_cycle_hours, "
                            "ROUND(100.0 * SUM(sla_breached) / COUNT(*), 1) AS sla_breach_pct, "
                            "ROUND(SUM(estimated_cost_eur), 2) AS total_cost_eur "
                            f"FROM cases WHERE {where_sql} "
                            "GROUP BY loan_type ORDER BY sla_breach_pct DESC"
                        )
                    },
                )
            )
            return ToolCallPlan(intent="loan_type_kpis", tool_calls=calls, extracted_filters=filters)

        # 11. Default: Executive Portfolio Overview
        where_parts = []
        if "min_amount_eur" in filters:
            where_parts.append(f"loan_amount_eur >= {filters['min_amount_eur']}")
        if "channel" in filters:
            where_parts.append(f"channel = '{filters['channel']}'")
        where_prefix = f"WHERE {' AND '.join(where_parts)} " if where_parts else ""
        calls.append(
            (
                "execute_safe_sql",
                {
                    "sql": (
                        "SELECT COUNT(*) AS total_cases, "
                        "SUM(CASE WHEN status = 'COMPLETED' THEN 1 ELSE 0 END) AS completed_cases, "
                        "SUM(CASE WHEN status = 'IN_PROGRESS' THEN 1 ELSE 0 END) AS open_cases, "
                        "ROUND(100.0 * SUM(CASE WHEN outcome = 'APPROVED' THEN 1 ELSE 0 END) / "
                        "NULLIF(SUM(CASE WHEN status = 'COMPLETED' THEN 1 ELSE 0 END), 0), 1) AS approval_rate_pct, "
                        "ROUND(AVG(CASE WHEN status = 'COMPLETED' THEN cycle_time_hours END), 1) AS avg_cycle_hours, "
                        "ROUND(100.0 * SUM(CASE WHEN status = 'COMPLETED' AND sla_breached = 1 THEN 1 ELSE 0 END) / "
                        "NULLIF(SUM(CASE WHEN status = 'COMPLETED' THEN 1 ELSE 0 END), 0), 1) AS sla_breach_pct, "
                        "ROUND(SUM(estimated_cost_eur), 2) AS total_cost_eur "
                        f"FROM cases {where_prefix}"
                    )
                },
            )
        )
        return ToolCallPlan(intent="executive_summary", tool_calls=calls, extracted_filters=filters)

    def repair_sql(self, question: str, failed_sql: str, error_message: str) -> str | None:
        return None

    def synthesize_answer(
        self,
        question: str,
        language: Literal["en", "sq"],
        plan: ToolCallPlan,
        tool_results: dict[str, Any],
    ) -> str:
        sq = language == "sq"
        intent = plan.intent

        if intent == "compliance_audit":
            audit = tool_results.get("get_conformance_audit", {})
            sql_rows = tool_results.get("execute_safe_sql", [])
            n_viol = len(sql_rows)
            exposure = audit.get("high_severity_exposure_eur", 0.0)
            fitness = audit.get("fitness_score_pct", 0.0)
            top_cases = ", ".join(
                f"{r['case_id']} ({r['loan_type']}, {r['loan_amount_eur']:,.0f} EUR, {r['branch']})"
                for r in sql_rows[:3]
            )
            if sq:
                return (
                    f"Auditimi i përputhshmërisë (Conformance Check) identifikoi **{n_viol} kredi** me vlerë "
                    f"≥ {plan.extracted_filters.get('min_amount_eur', 25000):,.0f} EUR të firmosura **pa miratimin e detyrueshëm të menaxherit**, "
                    f"me ekspozim financiar total **{exposure:,.2f} EUR** dhe Process Fitness **{fitness}%**. "
                    f"Rastet kryesore: {top_cases}."
                )
            return (
                f"The conformance audit flagged **{n_viol} high-value loans** signed **without mandatory Manager Approval**, "
                f"representing **{exposure:,.2f} EUR** in high-severity financial exposure (overall Process Fitness: **{fitness}%**). "
                f"Top flagged cases: {top_cases}."
            )

        if intent == "ml_sla_risk":
            ml = tool_results.get("get_high_risk_open_loans", {})
            crit = ml.get("critical_count", 0)
            high = ml.get("high_count", 0)
            total_open = ml.get("total_open_cases", 0)
            top_cases = ml.get("top_risk_cases", [])[:3]
            top_str = "; ".join(
                f"{c['case_id']} ({c['loan_type']}, {c['breach_probability']*100:.1f}% risk, {c['branch']})"
                for c in top_cases
            )
            if sq:
                return (
                    f"Nga **{total_open} kredi aktive** në proces, modeli ML parashikon **{crit} raste CRITICAL** "
                    f"dhe **{high} raste HIGH** që rrezikojnë shkeljen e SLA-së. "
                    f"Rastet më urgjente për eskalim: {top_str}."
                )
            return (
                f"Across **{total_open} active in-flight loans**, the ML risk predictor flags **{crit} CRITICAL** "
                f"and **{high} HIGH** risk cases likely to breach SLA. "
                f"Top priority cases for immediate escalation: {top_str}."
            )

        if intent == "financial_roi":
            fin = tool_results.get("get_financial_roi", {})
            total = fin.get("total_process_cost_eur", 0.0)
            waste = fin.get("avoidable_waste_eur", 0.0)
            waste_pct = fin.get("avoidable_waste_pct", 0.0)
            rework_c = fin.get("rework_direct_cost_eur", 0.0)
            sla_c = fin.get("sla_penalty_cost_eur", 0.0)
            scenarios = fin.get("what_if_scenarios", [])
            annual_total = sum(s["annualized_savings_eur"] for s in scenarios)
            if sq:
                return (
                    f"Kostoja totale e procesit është **{total:,.2f} EUR**, nga e cila **{waste:,.2f} EUR ({waste_pct}%)** "
                    f"është humbje e shmangshme (**{rework_c:,.2f} EUR** nga rework-u i dokumenteve dhe **{sla_c:,.2f} EUR** "
                    f"nga penalitetet SLA). Zbatimi i 2 skenarëve të përmirësimit sjell kursime të vlerësuara vjetore rreth "
                    f"**{annual_total:,.2f} EUR/vit**."
                )
            return (
                f"Total process spend is **{total:,.2f} EUR**, of which **{waste:,.2f} EUR ({waste_pct}%)** is avoidable waste "
                f"(**{rework_c:,.2f} EUR** direct document rework + **{sla_c:,.2f} EUR** SLA penalties). "
                f"Implementing the two simulated improvements yields an estimated **{annual_total:,.2f} EUR/year** in annualized savings."
            )

        if intent == "rework_channel_analysis":
            rows = tool_results.get("execute_safe_sql", [])
            fin = tool_results.get("get_financial_roi", {})
            breakdown = ", ".join(
                f"{r['channel']}: {r['rework_rate_pct']}% ({r['rework_cases']}/{r['total_cases']})"
                for r in rows
            )
            rework_c = fin.get("rework_direct_cost_eur", 0.0)
            if sq:
                return (
                    f"Norma e përsëritjeve (rework) sipas kanalit: **{breakdown}**. "
                    f"Kostoja direkte e rework-ut arrin **{rework_c:,.2f} EUR**, ku kanalet Partner dhe Branch "
                    f"gjenerojnë ndjeshëm më shumë dokumente të mangëta sesa Online."
                )
            return (
                f"Document rework rate by submission channel: **{breakdown}**. "
                f"Direct rework cost totals **{rework_c:,.2f} EUR**, showing that Partner and Branch channels "
                f"drive significantly more missing-document loops than Online intake."
            )

        if intent == "bottleneck_analysis":
            pm = tool_results.get("get_process_bottlenecks", {})
            bns = pm.get("bottlenecks", [])
            bn_text = "; ".join(
                f"{b['source']} -> {b['target']} (avg {b['avg_wait_hours']}h, p90 {b['p90_wait_hours']}h, {b['frequency']}x)"
                for b in bns[:3]
            )
            if sq:
                return (
                    f"Motori i Process Mining (DFG) zbuloi **{len(bns)} bottlenecks kryesorë**: {bn_text}."
                )
            return (
                f"The DFG Process Mining engine identified **{len(bns)} primary bottlenecks**: {bn_text}."
            )

        if intent == "process_variants":
            variants = tool_results.get("get_process_variants", [])
            top = variants[0] if variants else {}
            rework_vars = [v for v in variants if v.get("has_rework")]
            rw_info = (
                f"{rework_vars[0]['variant_id']} ({rework_vars[0]['sla_breach_rate_pct']}% SLA breach, {rework_vars[0]['avg_cycle_time_hours']}h)"
                if rework_vars
                else "N/A"
            )
            if sq:
                return (
                    f"Varianti kryesor është **{top.get('variant_id')}** ({top.get('case_count')} raste / {top.get('share_pct')}%, "
                    f"mesatarisht **{top.get('avg_cycle_time_hours')}h**, SLA breach **{top.get('sla_breach_rate_pct')}%**). "
                    f"Në kontrast, varianti kryesor me rework është **{rw_info}**."
                )
            return (
                f"The most frequent trace is **{top.get('variant_id')}** ({top.get('case_count')} cases / {top.get('share_pct')}%, "
                f"avg **{top.get('avg_cycle_time_hours')}h**, SLA breach **{top.get('sla_breach_rate_pct')}%**). "
                f"By contrast, the top rework variant is **{rw_info}**."
            )

        if intent == "branch_performance":
            rows = tool_results.get("execute_safe_sql", [])
            if not rows:
                return "Nuk u gjetën raste për filtrat e dhënë." if sq else "No cases matched the specified filters."
            summary_list = "; ".join(
                f"{r['branch']}: {r['avg_cycle_hours']}h avg ({r['completed_cases']} cases, {r['sla_breach_pct']}% SLA breach)"
                for r in rows
            )
            slowest = rows[0]
            if sq:
                return (
                    f"Dega më e ngadaltë është **{slowest['branch']}** me **{slowest['avg_cycle_hours']} orë** mesatarisht "
                    f"(shkelje SLA **{slowest['sla_breach_pct']}%**). Krahasimi i plotë: {summary_list}."
                )
            return (
                f"The slowest branch is **{slowest['branch']}** averaging **{slowest['avg_cycle_hours']}h** cycle time "
                f"(**{slowest['sla_breach_pct']}%** SLA breach rate). Full breakdown: {summary_list}."
            )

        if intent == "loan_type_kpis":
            rows = tool_results.get("execute_safe_sql", [])
            if not rows:
                return "Nuk u gjetën të dhëna për këtë lloj kredie." if sq else "No data found for that loan type."
            top = rows[0]
            details = "; ".join(
                f"{r['loan_type']}: {r['sla_breach_pct']}% SLA breach, {r['avg_cycle_hours']}h avg ({r['completed_cases']} cases)"
                for r in rows
            )
            if sq:
                return (
                    f"Kategoria me shkallën më të lartë të shkeljes së SLA-së është **{top['loan_type']}** "
                    f"(**{top['sla_breach_pct']}%**, kohë mesatare **{top['avg_cycle_hours']}h**). "
                    f"Detajet: {details}."
                )
            return (
                f"The highest SLA breach rate occurs in **{top['loan_type']}** loans (**{top['sla_breach_pct']}%**, "
                f"avg cycle **{top['avg_cycle_hours']}h**). Breakdown: {details}."
            )

        if intent == "department_workload":
            rows = tool_results.get("execute_safe_sql", [])
            details = "; ".join(
                f"{r['department']}: {r['total_events']} events (rework: {r['rework_events']}, cost: {r['total_dept_cost_eur']:,.0f} EUR)"
                for r in rows[:5]
            )
            if sq:
                return f"Ngarkesa e punës sipas departamentit: {details}."
            return f"Department workload breakdown: {details}."

        # Executive Summary fallback
        rows = tool_results.get("execute_safe_sql", [])
        row = rows[0] if rows else {}
        if sq:
            return (
                f"Përmbledhja e portofolit: **{row.get('total_cases', 0)} kredi** totale "
                f"(**{row.get('completed_cases', 0)}** të mbyllura, **{row.get('open_cases', 0)}** aktive), "
                f"normë aprovimi **{row.get('approval_rate_pct', 0)}%**, kohë mesatare **{row.get('avg_cycle_hours', 0)}h**, "
                f"shkelje SLA **{row.get('sla_breach_pct', 0)}%**, kosto totale **{row.get('total_cost_eur', 0):,.2f} EUR**."
            )
        return (
            f"Portfolio summary: **{row.get('total_cases', 0)} total loans** "
            f"(**{row.get('completed_cases', 0)}** completed, **{row.get('open_cases', 0)}** open), "
            f"**{row.get('approval_rate_pct', 0)}%** approval rate, **{row.get('avg_cycle_hours', 0)}h** avg cycle time, "
            f"**{row.get('sla_breach_pct', 0)}%** SLA breach rate, and **{row.get('total_cost_eur', 0):,.2f} EUR** total cost."
        )


class GeminiProvider(BaseLLMProvider):
    """Live Google Gemini REST API Provider with Self-Healing SQL Retry Loop."""

    provider_name = "gemini-2.5-flash"

    def __init__(
        self,
        api_key: str | None = None,
        model_name: str = "gemini-2.5-flash",
        timeout_seconds: float = 20.0,
    ) -> None:
        self.api_key = api_key or os.getenv("GEMINI_API_KEY")
        self.model_name = model_name
        self.provider_name = model_name
        self.timeout_seconds = timeout_seconds
        self._fallback = HybridAnalyticalProvider()

    def _call_gemini(self, prompt: str, json_mode: bool = False) -> str:
        if not self.api_key:
            raise RuntimeError("GEMINI_API_KEY is not configured.")
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.model_name}:generateContent?key={self.api_key}"
        )
        body: dict[str, Any] = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.1},
        }
        if json_mode:
            body["generationConfig"]["responseMimeType"] = "application/json"

        resp = requests.post(url, json=body, timeout=self.timeout_seconds)
        resp.raise_for_status()
        data = resp.json()
        return data["candidates"][0]["content"]["parts"][0]["text"]

    def plan_tools(self, question: str, language: Literal["en", "sq"]) -> ToolCallPlan:
        prompt = (
            "You are ProcLens AI's enterprise query planner. Choose 1-2 tool calls to answer the user's question.\n"
            f"{DATABASE_SCHEMA_CONTEXT}\n"
            "Available tools:\n"
            "- execute_safe_sql(sql: string) -> run a read-only SQLite SELECT query\n"
            "- get_process_bottlenecks() -> DFG bottlenecks & p90 waiting times\n"
            "- get_process_variants(top_n: int) -> top trace variants\n"
            "- get_conformance_audit(threshold_eur: float) -> compliance violations & fitness\n"
            "- get_financial_roi() -> avoidable waste & annualized ROI scenarios\n"
            "- get_high_risk_open_loans(limit: int) -> ML SLA breach predictions on open cases\n\n"
            'Return STRICT JSON: {"intent": "...", "tool_calls": [{"tool": "...", "arguments": {...}}]}\n'
            f"User question ({language}): {question}"
        )
        try:
            raw = self._call_gemini(prompt, json_mode=True)
            parsed = json.loads(raw)
            calls = [
                (item["tool"], item.get("arguments", {}))
                for item in parsed.get("tool_calls", [])
                if "tool" in item
            ]
            if calls:
                return ToolCallPlan(
                    intent=str(parsed.get("intent", "llm_planned")),
                    tool_calls=calls,
                )
        except Exception:
            pass
        return self._fallback.plan_tools(question, language)

    def repair_sql(self, question: str, failed_sql: str, error_message: str) -> str | None:
        prompt = (
            "Fix this read-only SQLite SELECT query so it runs cleanly without errors.\n"
            f"{DATABASE_SCHEMA_CONTEXT}\n"
            f"Question: {question}\n"
            f"Failed SQL: {failed_sql}\n"
            f"Error: {error_message}\n"
            'Return STRICT JSON: {"sql": "SELECT ..."}'
        )
        try:
            raw = self._call_gemini(prompt, json_mode=True)
            return json.loads(raw).get("sql")
        except Exception:
            return None

    def synthesize_answer(
        self,
        question: str,
        language: Literal["en", "sq"],
        plan: ToolCallPlan,
        tool_results: dict[str, Any],
    ) -> str:
        lang_instruction = "Albanian (Shqip)" if language == "sq" else "English"
        prompt = (
            f"You are ProcLens AI, an enterprise Process Mining & Banking Analytics Copilot.\n"
            f"Respond concisely in {lang_instruction} using ONLY the verified tool output below. "
            f"Never invent or estimate numbers not present in the data.\n\n"
            f"User question: {question}\n"
            f"Verified tool results (JSON): {json.dumps(tool_results, default=str)[:8000]}"
        )
        try:
            return self._call_gemini(prompt, json_mode=False).strip()
        except Exception:
            return self._fallback.synthesize_answer(question, language, plan, tool_results)
