from __future__ import annotations

import math
import re
import time
from typing import Any

import numpy as np
import pandas as pd

from app.profiling import _json_value, infer_column_role, infer_column_type
from app.llm_provider import AnalysisPlanner, ProviderError, ToolPlan
from app.sql_analysis import (
    SQLExecutionError,
    SQLValidationError,
    answer_for_sql_result,
    execute_readonly_sql,
)


class InvalidToolPlan(ValueError):
    pass


def _column(frame: pd.DataFrame, name: str) -> pd.Series:
    if not name or name not in frame.columns:
        raise InvalidToolPlan("The selected column is not in the active dataset.")
    return frame[name]


def _numeric_column(frame: pd.DataFrame, name: str) -> pd.Series:
    series = _column(frame, name)
    if infer_column_type(series) not in ("integer", "number"):
        raise InvalidToolPlan("The selected measure is not numeric.")
    return pd.to_numeric(series, errors="coerce").replace(
        [np.inf, -np.inf], np.nan
    )


def _format_number(value: float | int) -> str:
    return f"{value:,.8g}"


def schema_context(frame: pd.DataFrame) -> list[dict[str, str]]:
    return [
        {
            "name": str(name),
            "type": infer_column_type(frame[name]),
            "role": infer_column_role(
                str(name), frame[name], infer_column_type(frame[name])
            ),
        }
        for name in frame.columns
    ]


def deterministic_tool_plan(
    frame: pd.DataFrame, question: str
) -> ToolPlan | None:
    normalized = question.casefold()
    mentioned_columns = [
        str(column)
        for column in frame.columns
        if re.search(
            rf"(?<![\w]){re.escape(str(column).casefold())}(?![\w])",
            normalized,
        )
    ]
    numeric_columns = [
        column
        for column in mentioned_columns
        if infer_column_type(frame[column]) in ("integer", "number")
    ]
    categorical_columns = [
        column
        for column in mentioned_columns
        if infer_column_role(
            column, frame[column], infer_column_type(frame[column])
        )
        in ("category", "text", "date")
    ]

    if re.search(r"\b(rows?|records?|entries|observations)\b", normalized) and re.search(
        r"\b(how many|count|number of|total)\b", normalized
    ):
        return ToolPlan(action="row_count")

    if (
        re.search(r"\b(correlat(?:e|ion)|relationship|associated)\b", normalized)
        and len(numeric_columns) == 2
    ):
        return ToolPlan(
            action="correlation",
            column=numeric_columns[0],
            other_column=numeric_columns[1],
        )

    aggregation_terms: tuple[tuple[str, str], ...] = (
        (r"\b(sum|total)\b", "sum"),
        (r"\b(average|avg|mean)\b", "mean"),
        (r"\bmedian\b", "median"),
        (r"\b(minimum|min|lowest)\b", "min"),
        (r"\b(maximum|max|highest|largest)\b", "max"),
        (r"\b(standard deviation|std dev|spread)\b", "std"),
        (r"\b(count|how many)\b", "count"),
    )
    aggregation = next(
        (
            operation
            for pattern, operation in aggregation_terms
            if re.search(pattern, normalized)
        ),
        None,
    )
    asks_grouped = bool(
        re.search(r"\b(by|per|group(?:ed)?|breakdown)\b", normalized)
    )
    if asks_grouped and aggregation is None and len(numeric_columns) == 1:
        aggregation = "sum"
    if aggregation and len(numeric_columns) == 1:
        if asks_grouped and len(categorical_columns) == 1:
            grouped_aggregation = (
                aggregation if aggregation in ("sum", "mean", "count") else None
            )
            if grouped_aggregation:
                return ToolPlan(
                    action="group_aggregate",
                    column=numeric_columns[0],
                    group_by=categorical_columns[0],
                    aggregation=grouped_aggregation,
                )
        elif not asks_grouped:
            return ToolPlan(
                action="aggregate",
                column=numeric_columns[0],
                aggregation=aggregation,
            )

    if len(mentioned_columns) == 1 and re.search(
        r"\b(summary|summarize|describe|statistics|stats|missing|distinct|unique|"
        r"distribution|profile|values)\b",
        normalized,
    ):
        return ToolPlan(
            action="column_summary", column=mentioned_columns[0]
        )
    return None


def _column_summary(frame: pd.DataFrame, column_name: str) -> dict[str, Any]:
    series = _column(frame, column_name)
    summary: dict[str, Any] = {
        "column": column_name,
        "type": infer_column_type(series),
        "row_count": len(series),
        "missing_count": int(series.isna().sum()),
        "distinct_count": int(series.nunique(dropna=True)),
    }
    if summary["type"] in ("integer", "number"):
        values = _numeric_column(frame, column_name).dropna()
        if not values.empty:
            mean = float(values.mean())
            std = float(values.std(ddof=1)) if len(values) > 1 else 0.0
            if not math.isfinite(mean) or not math.isfinite(std):
                raise InvalidToolPlan(
                    "The selected numeric field exceeds the supported numeric range."
                )
            summary["statistics"] = {
                "min": _json_value(values.min()),
                "max": _json_value(values.max()),
                "mean": round(mean, 4),
                "median": _json_value(values.median()),
                "std": round(std, 4),
            }
    else:
        summary["top_values"] = [
            {"value": _json_value(value), "count": int(count)}
            for value, count in series.value_counts(dropna=True).head(5).items()
        ]
    return summary


def _aggregate(
    frame: pd.DataFrame, column_name: str, aggregation: str
) -> dict[str, Any]:
    values = _numeric_column(frame, column_name).dropna()
    if aggregation not in ("sum", "mean", "median", "min", "max", "count", "std"):
        raise InvalidToolPlan("The selected aggregation is not supported.")
    if values.empty:
        raise InvalidToolPlan("The selected numeric field has no usable values.")
    result: int | float
    if aggregation == "sum":
        result = float(values.sum())
    elif aggregation == "mean":
        result = float(values.mean())
    elif aggregation == "median":
        result = float(values.median())
    elif aggregation == "min":
        result = float(values.min())
    elif aggregation == "max":
        result = float(values.max())
    elif aggregation == "count":
        result = int(values.count())
    else:
        result = float(values.std(ddof=1)) if len(values) > 1 else 0.0
    if not math.isfinite(float(result)):
        raise InvalidToolPlan("The computed aggregate is outside the supported numeric range.")
    return {
        "column": column_name,
        "aggregation": aggregation,
        "value": _json_value(result),
        "non_missing_count": int(values.count()),
    }


def _group_aggregate(
    frame: pd.DataFrame,
    group_column: str,
    value_column: str,
    aggregation: str,
    limit: int,
) -> dict[str, Any]:
    group_series = _column(frame, group_column)
    group_role = infer_column_role(
        group_column, group_series, infer_column_type(group_series)
    )
    if group_role not in ("category", "text", "date"):
        raise InvalidToolPlan("The selected group-by field is not categorical.")
    values = _numeric_column(frame, value_column)
    if aggregation not in ("sum", "mean", "count"):
        raise InvalidToolPlan("Grouped analysis supports sum, mean, or count.")
    working = pd.DataFrame({"group": group_series, "value": values})
    if aggregation == "count":
        grouped = working.groupby("group", dropna=False, observed=True)["value"].count()
    else:
        grouped = working.groupby("group", dropna=False, observed=True)["value"].agg(
            aggregation
        )
    grouped = grouped.replace([np.inf, -np.inf], np.nan)
    grouped = grouped.dropna().sort_values(
        ascending=False, kind="mergesort"
    )
    groups = [
        {"group": _json_value(group), "value": _json_value(value)}
        for group, value in grouped.head(limit).items()
    ]
    return {
        "group_by": group_column,
        "column": value_column,
        "aggregation": aggregation,
        "groups": groups,
        "group_count": int(len(grouped)),
        "returned_groups": len(groups),
    }


def _correlation(
    frame: pd.DataFrame, column_a: str, column_b: str
) -> dict[str, Any]:
    values_a = _numeric_column(frame, column_a)
    values_b = _numeric_column(frame, column_b)
    pairs = pd.DataFrame({"a": values_a, "b": values_b}).dropna()
    if len(pairs) < 3:
        raise InvalidToolPlan("Correlation needs at least three complete row pairs.")
    coefficient = pairs["a"].corr(pairs["b"], method="pearson")
    if pd.isna(coefficient):
        raise InvalidToolPlan("The selected fields do not have a defined correlation.")
    return {
        "column_a": column_a,
        "column_b": column_b,
        "method": "Pearson",
        "coefficient": round(float(coefficient), 4),
        "pair_count": len(pairs),
    }


def execute_tool(frame: pd.DataFrame, plan: ToolPlan) -> dict[str, Any]:
    if plan.action == "row_count":
        return {"action": "row_count", "row_count": int(len(frame))}

    if plan.action == "column_summary":
        return {
            "action": "column_summary",
            **_column_summary(frame, plan.column),
        }

    if plan.action == "aggregate":
        return {
            "action": "aggregate",
            **_aggregate(frame, plan.column, plan.aggregation),
        }

    if plan.action == "group_aggregate":
        return {
            "action": "group_aggregate",
            **_group_aggregate(
                frame, plan.group_by, plan.column, plan.aggregation, plan.limit
            ),
        }

    if plan.action == "correlation":
        return {
            "action": "correlation",
            **_correlation(frame, plan.column, plan.other_column),
        }

    raise InvalidToolPlan("The selected analysis action is not available.")


def _answer_for(result: dict[str, Any]) -> tuple[str, str, Any]:
    action = result["action"]
    if action == "row_count":
        count = result["row_count"]
        return (
            f"The active dataset contains {count:,} rows.",
            f"Row count: {count:,}",
            count,
        )
    if action == "column_summary":
        column = result["column"]
        if "statistics" in result:
            stats = result["statistics"]
            answer = (
                f"{column} has {result['missing_count']:,} missing values and "
                f"{result['distinct_count']:,} distinct values. Its mean is "
                f"{_format_number(stats['mean'])} and its median is "
                f"{_format_number(stats['median'])}."
            )
            value = stats
            label = f"Descriptive statistics for {column}"
        else:
            answer = (
                f"{column} has {result['missing_count']:,} missing values and "
                f"{result['distinct_count']:,} distinct values."
            )
            value = {
                "missing_count": result["missing_count"],
                "distinct_count": result["distinct_count"],
                "top_values": result.get("top_values", []),
            }
            label = f"Quality summary for {column}"
        return answer, label, value
    if action == "aggregate":
        aggregation = result["aggregation"]
        value = result["value"]
        answer = (
            f"The {aggregation} of {result['column']} is "
            f"{_format_number(value)} (computed from "
            f"{result['non_missing_count']:,} non-missing values)."
        )
        return answer, f"{aggregation.title()} of {result['column']}", value
    if action == "group_aggregate":
        groups = result["groups"]
        if not groups:
            return "There are no groups with usable numeric values.", "Grouped result", []
        top = groups[0]
        answer = (
            f"{top['group']} has the highest {result['aggregation']} of "
            f"{result['column']} at {_format_number(top['value'])}."
        )
        return answer, f"{result['aggregation'].title()} by {result['group_by']}", groups
    coefficient = result["coefficient"]
    direction = "positive" if coefficient > 0 else "negative" if coefficient < 0 else "no"
    answer = (
        f"{result['method']} correlation between {result['column_a']} and "
        f"{result['column_b']} is {coefficient:+.6g}, indicating a {direction} "
        f"linear association across {result['pair_count']:,} complete rows. "
        "Correlation does not establish causation."
    )
    return answer, "Pearson correlation", coefficient


def analyze_question(
    frame: pd.DataFrame,
    question: str,
    planner: AnalysisPlanner | None,
    *,
    local_first: bool = True,
    context: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    started = time.perf_counter()
    schema = schema_context(frame)
    plan = deterministic_tool_plan(frame, question) if local_first else None
    mode = "deterministic"
    provider_name = "local Python"
    model_name = "deterministic intent rules"
    provider_warning: str | None = None
    if plan is None and planner is not None:
        try:
            plan = (
                planner.select_tool(question, schema, context=context)
                if context
                else planner.select_tool(question, schema)
            )
            mode = "tool-based"
            provider_name = "google_genai"
            model_name = planner.model
        except ProviderError as exc:
            plan = deterministic_tool_plan(frame, question)
            if plan is None:
                raise
            mode = "deterministic fallback"
            provider_warning = (
                "Gemma was unavailable, so this clearly supported question was "
                "routed locally and calculated with Python."
            )
    elif plan is None:
        plan = deterministic_tool_plan(frame, question)
        if plan is not None:
            mode = "deterministic fallback"
            provider_warning = (
                "AI planning is unavailable, so this clearly supported question "
                "was routed locally and calculated with Python."
            )
        else:
            mode = "deterministic"
            provider_warning = (
                "AI planning is unavailable; this question does not match a "
                "supported local analysis."
            )

    if plan is not None and plan.action == "unsupported" and mode == "tool-based":
        local_plan = deterministic_tool_plan(frame, question)
        if local_plan is not None:
            plan = local_plan
            mode = "deterministic fallback"
            provider_name = "local Python"
            model_name = "deterministic intent rules"
            provider_warning = (
                "Gemma could not map this clearly supported question, so it was "
                "routed locally and calculated with Python."
            )

    if plan is None:
        return {
            "question": question,
            "status": "unsupported",
            "answer": (
                "I could not map that question to a supported deterministic "
                "analysis. Try asking about row counts, a column summary, a numeric "
                "aggregate, grouped totals, or a correlation."
            ),
            "execution": {
                "mode": mode,
                "provider": provider_name,
                "model": model_name,
                "action": "unsupported",
                "latency_ms": round((time.perf_counter() - started) * 1000),
            },
            "proposal": ToolPlan(action="unsupported").model_dump(),
            "result": None,
            "evidence": [],
            "warnings": [
                provider_warning or "No calculation was run for this question."
            ],
        }

    execution = {
        "mode": mode,
        "provider": provider_name,
        "model": model_name,
        "action": plan.action,
    }

    if plan.action == "unsupported":
        return {
            "question": question,
            "status": "unsupported",
            "answer": (
                "I could not map that question to a supported deterministic "
                "analysis. Try asking about row counts, a column summary, a numeric "
                "aggregate, grouped totals, or a correlation."
            ),
            "execution": {
                **execution,
                "latency_ms": round((time.perf_counter() - started) * 1000),
            },
            "proposal": plan.model_dump(),
            "result": None,
            "evidence": [],
            "warnings": [
                provider_warning or "No calculation was run for this question."
            ],
        }

    try:
        result = execute_tool(frame, plan)
    except InvalidToolPlan:
        return {
            "question": question,
            "status": "unsupported",
            "answer": (
                "I could not safely match the question to the active dataset "
                "schema. Check the field names or ask a simpler question."
            ),
            "execution": {
                **execution,
                "latency_ms": round((time.perf_counter() - started) * 1000),
            },
            "proposal": plan.model_dump(),
            "result": None,
            "evidence": [],
            "warnings": ["The proposed fields or operation did not pass validation."],
        }

    answer, evidence_label, evidence_value = _answer_for(result)
    evidence = [
        {
            "id": "e1",
            "label": evidence_label,
            "value": evidence_value,
            "method": result.get("method", result["action"]),
            "source_columns": [
                name for name in (plan.column, plan.other_column, plan.group_by) if name
            ],
        }
    ]
    return {
        "question": question,
        "status": "answered",
        "answer": answer,
        "execution": {
            **execution,
            "latency_ms": round((time.perf_counter() - started) * 1000),
        },
        "proposal": plan.model_dump(),
        "result": result,
        "evidence": evidence,
        "warnings": [provider_warning] if provider_warning else [],
    }


def analyze_sql_question(
    frame: pd.DataFrame,
    question: str,
    planner: AnalysisPlanner | None,
    *,
    context: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    started = time.perf_counter()
    schema = schema_context(frame)
    provider_warning: str | None = None
    try:
        if planner is None:
            raise ProviderError("AI SQL planning is unavailable.")
        sql = (
            planner.draft_sql(question, schema, context=context)
            if context
            else planner.draft_sql(question, schema)
        )
        provider_name = "google_genai"
        model_name = planner.model
        execution_mode = "sql"
    except ProviderError as exc:
        plan = deterministic_tool_plan(frame, question)
        if plan is None:
            raise
        sql = _sql_for_tool_plan(plan)
        provider_name = "local Python"
        model_name = "deterministic SQL templates"
        execution_mode = "sql → deterministic fallback"
        provider_warning = (
            "Gemma was unavailable, so a supported read-only SQL query was "
            "constructed locally and validated before execution."
        )
    execution = {
        "mode": execution_mode,
        "provider": provider_name,
        "model": model_name,
        "action": "read_only_query",
    }

    try:
        result = execute_readonly_sql(frame, sql)
    except (SQLValidationError, SQLExecutionError) as exc:
        local_plan = (
            deterministic_tool_plan(frame, question)
            if provider_name == "google_genai"
            else None
        )
        if local_plan is not None:
            sql = _sql_for_tool_plan(local_plan)
            try:
                result = execute_readonly_sql(frame, sql)
            except (SQLValidationError, SQLExecutionError):
                result = None
            if result is not None:
                execution["mode"] = "sql → deterministic fallback"
                execution["provider"] = "local Python"
                execution["model"] = "deterministic SQL templates"
                provider_warning = (
                    "Gemma's SQL proposal did not pass validation, so a supported "
                    "read-only query was constructed locally and validated instead."
                )
            else:
                return {
                    "question": question,
                    "status": "blocked",
                    "answer": "The proposed SQL was not run because it did not pass safety checks.",
                    "execution": {
                        **execution,
                        "latency_ms": round((time.perf_counter() - started) * 1000),
                    },
                    "proposal": {"sql": sql},
                    "result": None,
                    "evidence": [],
                    "warnings": [str(exc)],
                }
        else:
            return {
                "question": question,
                "status": "blocked",
                "answer": "The proposed SQL was not run because it did not pass safety checks.",
                "execution": {
                    **execution,
                    "latency_ms": round((time.perf_counter() - started) * 1000),
                },
                "proposal": {"sql": sql},
                "result": None,
                "evidence": [],
                "warnings": [str(exc)],
            }

    return {
        "question": question,
        "status": "answered",
        "answer": answer_for_sql_result(result),
        "execution": {
            **execution,
            "latency_ms": round((time.perf_counter() - started) * 1000),
        },
        "proposal": {"sql": result["executed_sql"]},
        "result": result,
        "evidence": [
            {
                "id": "e1",
                "label": "Read-only DuckDB result",
                "value": {
                    "row_count": result["row_count"],
                    "truncated": result["truncated"],
                    "columns": result["columns"],
                },
                "method": "DuckDB",
                "source_columns": result["columns"],
            }
        ],
        "warnings": [
            *([provider_warning] if provider_warning else []),
            "SQL ran against the active dataset only."
            + (
                f" Results are limited to {result['row_count']:,} displayed rows."
                if result["truncated"]
                else ""
            )
        ],
    }


def _sql_identifier(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _sql_for_tool_plan(plan: ToolPlan) -> str:
    column = _sql_identifier(plan.column)
    if plan.action == "row_count":
        return "SELECT COUNT(*) AS row_count FROM active_dataset"
    if plan.action == "column_summary":
        return (
            f"SELECT COUNT(*) - COUNT({column}) AS missing_count, "
            f"COUNT(DISTINCT {column}) AS distinct_count "
            "FROM active_dataset"
        )
    if plan.action == "aggregate":
        functions = {
            "sum": "SUM",
            "mean": "AVG",
            "median": "MEDIAN",
            "min": "MIN",
            "max": "MAX",
            "count": "COUNT",
            "std": "STDDEV_SAMP",
        }
        function = functions.get(plan.aggregation)
        if function is None:
            raise InvalidToolPlan("The selected SQL aggregation is not supported.")
        return (
            f"SELECT {function}({column}) AS value "
            "FROM active_dataset"
        )
    if plan.action == "group_aggregate":
        functions = {"sum": "SUM", "mean": "AVG", "count": "COUNT"}
        function = functions.get(plan.aggregation)
        if function is None:
            raise InvalidToolPlan("The selected grouped SQL aggregation is not supported.")
        group_column = _sql_identifier(plan.group_by)
        return (
            f"SELECT {group_column} AS group, {function}({column}) AS value "
            "FROM active_dataset "
            f"GROUP BY {group_column} ORDER BY value DESC LIMIT {plan.limit}"
        )
    if plan.action == "correlation":
        other_column = _sql_identifier(plan.other_column)
        return (
            f"SELECT CORR({column}, {other_column}) AS correlation "
            "FROM active_dataset"
        )
    raise InvalidToolPlan("No deterministic SQL template supports this question.")


def analyze_auto_question(
    frame: pd.DataFrame,
    question: str,
    planner: AnalysisPlanner | None,
    *,
    context: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    started = time.perf_counter()
    tool_result = analyze_question(frame, question, planner, context=context)
    if tool_result["status"] == "answered":
        tool_result["execution"]["mode"] = f"auto → {tool_result['execution']['mode']}"
        tool_result["execution"]["latency_ms"] = round(
            (time.perf_counter() - started) * 1000
        )
        return tool_result

    if planner is None:
        return tool_result

    sql_result = analyze_sql_question(frame, question, planner, context=context)
    sql_result["execution"]["mode"] = "auto → sql"
    sql_result["execution"]["latency_ms"] = round(
        (time.perf_counter() - started) * 1000
    )
    if tool_result["warnings"]:
        sql_result["warnings"].insert(
            0, "The question was not supported by the deterministic tool path."
        )
    return sql_result
