"""Enterprise Multi-Layer SQL Security Guardrail (AST-Level via sqlglot).

Defense-in-depth protections for AI-generated SQL queries:
  Layer 1: Single-statement enforcement (blocks `; DROP TABLE ...` chaining).
  Layer 2: Strict AST read-only whitelist (only SELECT / UNION + CTEs allowed;
           explicitly walks AST to reject DML/DDL/PRAGMA/ATTACH/Command nodes).
  Layer 3: Analytical table whitelist (blocks `sqlite_master`, `ai_audit_logs`, etc.).
  Layer 4: Automatic row-limit clamping (`LIMIT <= MAX_ROWS`) to prevent DoS.
  Layer 5: SQLite read-only URI connection (`mode=ro`) + `PRAGMA query_only = ON`
           + hard VM step timeout via `set_progress_handler`.
"""

from __future__ import annotations

import sqlite3
import time
from pathlib import Path
from typing import Any

import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError

from proclens.ai.models import SQLValidationResult
from proclens.config import DEFAULT_DB_PATH

ALLOWED_TABLES: frozenset[str] = frozenset(
    {
        "processes",
        "cases",
        "events",
        "v_activity_transitions",
    }
)

FORBIDDEN_AST_NODES = (
    exp.Insert,
    exp.Update,
    exp.Delete,
    exp.Drop,
    exp.Alter,
    exp.Create,
    exp.Command,
    exp.Pragma,
    exp.Attach,
    exp.Detach,
    exp.Transaction,
    exp.Commit,
    exp.Rollback,
    exp.Merge,
    exp.TruncateTable,
)

MAX_SAFE_ROWS = 100
DEFAULT_TIMEOUT_SECONDS = 3.0


def validate_sql_ast(
    raw_sql: str,
    max_rows: int = MAX_SAFE_ROWS,
) -> SQLValidationResult:
    """Parse and validate a SQL string against all AST security layers."""
    cleaned = raw_sql.strip()
    if not cleaned:
        return SQLValidationResult(
            is_safe=False,
            original_sql=raw_sql,
            blocked_reason="Empty SQL query.",
        )

    # Layer 1: Parse and enforce exactly one statement
    try:
        parsed_statements = sqlglot.parse(cleaned, read="sqlite")
    except ParseError as exc:
        return SQLValidationResult(
            is_safe=False,
            original_sql=raw_sql,
            blocked_reason=f"SQL syntax parse error: {exc}",
        )

    non_empty = [stmt for stmt in parsed_statements if stmt is not None]
    if len(non_empty) != 1:
        return SQLValidationResult(
            is_safe=False,
            original_sql=raw_sql,
            blocked_reason=(
                f"Multi-statement SQL is strictly forbidden (found {len(non_empty)} statements)."
            ),
        )

    root = non_empty[0]

    # Layer 2: Root must be SELECT or UNION/INTERSECT/EXCEPT; no forbidden nodes anywhere
    if not isinstance(root, (exp.Select, exp.Union)):
        return SQLValidationResult(
            is_safe=False,
            original_sql=raw_sql,
            blocked_reason=(
                f"Only read-only SELECT queries are permitted; got `{type(root).__name__}`."
            ),
        )

    for node in root.walk():
        if isinstance(node, FORBIDDEN_AST_NODES):
            return SQLValidationResult(
                is_safe=False,
                original_sql=raw_sql,
                blocked_reason=(
                    f"Forbidden SQL operation detected in AST: `{type(node).__name__}`."
                ),
            )

    # Layer 3: Table whitelist check (excluding CTE alias names)
    cte_names = {
        cte.alias_or_name.lower()
        for cte in root.find_all(exp.CTE)
        if cte.alias_or_name
    }

    referenced_tables: list[str] = []
    for table_node in root.find_all(exp.Table):
        tbl_name = table_node.name.lower()
        if not tbl_name or tbl_name in cte_names:
            continue
        if tbl_name not in ALLOWED_TABLES:
            return SQLValidationResult(
                is_safe=False,
                original_sql=raw_sql,
                referenced_tables=sorted(set(referenced_tables + [tbl_name])),
                blocked_reason=(
                    f"Access to table `{tbl_name}` is blocked. "
                    f"Allowed tables: {sorted(ALLOWED_TABLES)}."
                ),
            )
        referenced_tables.append(tbl_name)

    # Layer 4: Enforce or clamp LIMIT clause in AST
    enforced_limit = max_rows
    if isinstance(root, exp.Select):
        existing_limit = root.args.get("limit")
        if existing_limit is not None:
            limit_expr = existing_limit.expression
            if isinstance(limit_expr, exp.Literal) and limit_expr.is_int:
                requested = int(limit_expr.this)
                enforced_limit = min(max(1, requested), max_rows)
                root.set("limit", exp.Limit(expression=exp.Literal.number(enforced_limit)))
            else:
                root.set("limit", exp.Limit(expression=exp.Literal.number(max_rows)))
        else:
            root.set("limit", exp.Limit(expression=exp.Literal.number(max_rows)))

    normalized_sql = root.sql(dialect="sqlite")

    return SQLValidationResult(
        is_safe=True,
        original_sql=raw_sql,
        normalized_sql=normalized_sql,
        referenced_tables=sorted(set(referenced_tables)),
        enforced_limit=enforced_limit,
    )


def execute_safe_sql(
    raw_sql: str,
    db_path: Path = DEFAULT_DB_PATH,
    max_rows: int = MAX_SAFE_ROWS,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
) -> tuple[SQLValidationResult, list[dict[str, Any]]]:
    """Validate SQL via AST guardrail, then execute in strict read-only mode."""
    validation = validate_sql_ast(raw_sql, max_rows=max_rows)
    if not validation.is_safe or not validation.normalized_sql:
        raise PermissionError(validation.blocked_reason or "SQL query rejected by guardrail.")

    if not db_path.exists():
        raise FileNotFoundError(f"Database file not found: {db_path}")

    # Layer 5: Strict read-only SQLite URI + query_only PRAGMA + execution timeout
    ro_uri = f"file:{db_path.resolve().as_posix()}?mode=ro"
    conn = sqlite3.connect(ro_uri, uri=True)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA query_only = ON;")
        deadline = time.monotonic() + timeout_seconds

        def _check_timeout() -> int:
            return 1 if time.monotonic() > deadline else 0

        conn.set_progress_handler(_check_timeout, 10_000)
        rows = conn.execute(validation.normalized_sql).fetchall()
        return validation, [dict(r) for r in rows]
    finally:
        conn.close()
