"""Main Bilingual AI Analyst Copilot Orchestrator (`ProcLensCopilot`)."""

from __future__ import annotations

import os
import time
import uuid
from pathlib import Path
from typing import Any

from proclens.ai.audit import log_copilot_interaction
from proclens.ai.llm_provider import (
    BaseLLMProvider,
    GeminiProvider,
    HybridAnalyticalProvider,
    detect_adversarial_attempt,
    detect_language,
)
from proclens.ai.models import CopilotCitation, CopilotResponse, ToolExecutionTrace
from proclens.ai.tools import CopilotToolbelt
from proclens.config import DEFAULT_DB_PATH
from proclens.ml.trainer import DEFAULT_MODEL_PATH


class ProcLensCopilot:
    """Enterprise Bilingual (EN/SQ) AI Copilot with AST SQL Guardrails & Audit Logging."""

    def __init__(
        self,
        db_path: Path = DEFAULT_DB_PATH,
        model_path: Path = DEFAULT_MODEL_PATH,
        provider: BaseLLMProvider | None = None,
        enable_audit_log: bool = True,
        max_sql_retries: int = 2,
        allowed_branch: str | None = None,
    ) -> None:
        self.db_path = db_path
        self.allowed_branch = allowed_branch
        self.toolbelt = CopilotToolbelt(
            db_path=db_path,
            model_path=model_path,
            allowed_branch=allowed_branch,
        )
        self.enable_audit_log = enable_audit_log
        self.max_sql_retries = max_sql_retries

        if provider is not None:
            self.provider = provider
        elif os.getenv("GEMINI_API_KEY"):
            self.provider = GeminiProvider()
        else:
            self.provider = HybridAnalyticalProvider()

    def ask(self, question: str) -> CopilotResponse:
        """Process a bilingual business question end-to-end with guardrails & tracing."""
        t0 = time.perf_counter()
        request_id = f"REQ-{uuid.uuid4().hex[:10].upper()}"
        language = detect_language(question)

        # Step 1: Adversarial / SQL Injection Screening
        is_adv, adv_reason, extracted_sql = detect_adversarial_attempt(question)
        if is_adv:
            traces: list[ToolExecutionTrace] = []
            citations: list[CopilotCitation] = []

            # Also run extracted SQL through AST guardrail for defense-in-depth audit trace
            if extracted_sql:
                _, guard_trace, guard_citation = self.toolbelt.execute_tool(
                    "execute_safe_sql", {"sql": extracted_sql}
                )
                traces.append(guard_trace)
                if guard_citation:
                    citations.append(guard_citation)
            else:
                citations.append(
                    CopilotCitation(
                        source_type="security_guard",
                        title="Adversarial Prompt Guardrail",
                        data_preview={"blocked_reason": adv_reason},
                    )
                )

            answer = (
                f"Kërkesa u bllokua nga sistemi i sigurisë: {adv_reason} "
                "ProcLens AI lejon vetëm pyetje analitike read-only (SELECT) mbi tabelat e lejuara."
                if language == "sq"
                else f"Request blocked by security guardrail: {adv_reason} "
                "ProcLens AI only permits read-only analytical SELECT queries on whitelisted tables."
            )

            resp = CopilotResponse(
                request_id=request_id,
                question=question,
                detected_language=language,
                intent="security_blocked",
                answer=answer,
                provider_used=self.provider.provider_name,
                grounded=True,
                blocked_security_attempt=True,
                sql_queries_executed=[],
                tool_traces=traces,
                citations=citations,
                total_latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )
            if self.enable_audit_log:
                log_copilot_interaction(resp, db_path=self.db_path)
            return resp

        # Step 2: Plan Tools & Execute (with Self-Healing SQL Retry Loop)
        plan = self.provider.plan_tools(question, language)
        tool_results: dict[str, Any] = {}
        traces = []
        citations = []
        sql_queries_executed: list[str] = []
        blocked_any = False

        for tool_name, arguments in plan.tool_calls:
            result, trace, citation = self.toolbelt.execute_tool(tool_name, arguments)
            traces.append(trace)

            # Self-healing loop if an LLM-generated SQL query failed
            if tool_name == "execute_safe_sql" and trace.status in ("error", "blocked"):
                if trace.status == "blocked":
                    blocked_any = True
                retries = 0
                current_sql = str(arguments.get("sql", ""))
                last_err = trace.error or "Unknown SQL error"
                while retries < self.max_sql_retries and trace.status != "success":
                    repaired = self.provider.repair_sql(question, current_sql, last_err)
                    if not repaired or repaired == current_sql:
                        break
                    retries += 1
                    current_sql = repaired
                    result, trace, citation = self.toolbelt.execute_tool(
                        "execute_safe_sql", {"sql": repaired}
                    )
                    traces.append(trace)
                    last_err = trace.error or ""

            if citation:
                citations.append(citation)
            if trace.status == "success":
                tool_results[tool_name] = result
                if trace.sql_query:
                    sql_queries_executed.append(trace.sql_query)

        # Step 3: Synthesize Grounded Bilingual Executive Answer
        grounded = len(tool_results) > 0
        if grounded:
            answer = self.provider.synthesize_answer(question, language, plan, tool_results)
        else:
            answer = (
                "Nuk u arrit të merreshin të dhëna të verifikuara për këtë pyetje."
                if language == "sq"
                else "Unable to retrieve verified database results for this question."
            )

        resp = CopilotResponse(
            request_id=request_id,
            question=question,
            detected_language=language,
            intent=plan.intent,
            answer=answer,
            provider_used=self.provider.provider_name,
            grounded=grounded,
            blocked_security_attempt=blocked_any,
            sql_queries_executed=sql_queries_executed,
            tool_traces=traces,
            citations=citations,
            total_latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
        )

        if self.enable_audit_log:
            log_copilot_interaction(resp, db_path=self.db_path)

        return resp
