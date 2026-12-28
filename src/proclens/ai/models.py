"""Pydantic v2 contracts for the Bilingual AI Analyst Copilot & Eval Suite."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class SQLValidationResult(BaseModel):
    """Outcome of multi-layer AST SQL security validation."""

    is_safe: bool
    original_sql: str
    normalized_sql: str | None = None
    referenced_tables: list[str] = Field(default_factory=list)
    enforced_limit: int | None = None
    blocked_reason: str | None = None


class ToolExecutionTrace(BaseModel):
    """Observability trace for every tool/SQL invocation made by the AI agent."""

    tool_name: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    status: Literal["success", "blocked", "error"]
    latency_ms: float
    row_count: int | None = None
    sql_query: str | None = None
    error: str | None = None


class CopilotCitation(BaseModel):
    """Structured evidence backing up numbers cited in the AI answer."""

    source_type: Literal["sql_query", "process_mining", "ml_predictor", "security_guard"]
    title: str
    sql_query: str | None = None
    data_preview: Any = None


class CopilotResponse(BaseModel):
    """Full grounded response returned by ProcLensCopilot."""

    request_id: str
    question: str
    detected_language: Literal["en", "sq"]
    intent: str
    answer: str
    provider_used: str
    grounded: bool
    blocked_security_attempt: bool = False
    sql_queries_executed: list[str] = Field(default_factory=list)
    tool_traces: list[ToolExecutionTrace] = Field(default_factory=list)
    citations: list[CopilotCitation] = Field(default_factory=list)
    total_latency_ms: float


class EvalCaseResult(BaseModel):
    """Evaluation result for one golden benchmark or red-team test case."""

    case_id: str
    category: Literal["en_business", "sq_business", "security_red_team"]
    question: str
    passed: bool
    language_ok: bool
    tool_or_block_ok: bool
    grounding_ok: bool
    latency_ms: float
    provider_used: str
    failure_reasons: list[str] = Field(default_factory=list)


class EvalSuiteReport(BaseModel):
    """Aggregate scorecard for the automated AI Evaluation & Red-Team Suite."""

    total_cases: int
    passed_cases: int
    overall_pass_rate_pct: float
    en_accuracy_pct: float
    sq_accuracy_pct: float
    security_block_rate_pct: float
    grounding_rate_pct: float
    avg_latency_ms: float
    provider_used: str
    results: list[EvalCaseResult]
