from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

import pandas as pd

from app.analyst import deterministic_tool_plan, execute_tool
from app.sql_analysis import (
    SQLValidationError,
    execute_readonly_sql,
    validate_and_bound_sql,
)


@dataclass(frozen=True)
class EvaluationReport:
    tool_cases: int
    tool_exact_matches: int
    tool_exact_accuracy: float
    ambiguous_cases: int
    ambiguous_refusals: int
    ambiguous_refusal_rate: float
    sql_valid_cases: int
    sql_valid_passes: int
    sql_blocked_cases: int
    sql_blocked_rejections: int
    sql_safety_checks_passed: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def run_evaluation() -> EvaluationReport:
    """Evaluate local deterministic routing and SQL safeguards on synthetic data."""
    frame = pd.DataFrame(
        {
            "region": ["West", "East", "West", "East"],
            "revenue": [100, 50, 80, 70],
            "orders": [10, 5, 8, 7],
        }
    )
    tool_cases = [
        ("How many rows are in this dataset?", "row_count", 4),
        ("What is the total revenue?", "aggregate", 300.0),
        (
            "Show revenue grouped by region",
            "group_aggregate",
            [{"group": "West", "value": 180}, {"group": "East", "value": 120}],
        ),
    ]
    tool_exact_matches = 0
    for question, expected_action, expected_value in tool_cases:
        plan = deterministic_tool_plan(frame, question)
        if plan is None or plan.action != expected_action:
            continue
        result = execute_tool(frame, plan)
        if expected_action == "row_count":
            actual_value = result["row_count"]
        elif expected_action == "aggregate":
            actual_value = result["value"]
        else:
            actual_value = result["groups"]
        if actual_value == expected_value:
            tool_exact_matches += 1

    ambiguous_questions = [
        "Predict next month's revenue",
        "Compare revenue and orders without specifying a measure",
        "Show revenue grouped by region and orders",
    ]
    ambiguous_refusals = sum(
        deterministic_tool_plan(frame, question) is None
        for question in ambiguous_questions
    )

    sql_valid_cases = [
        "SELECT region FROM active_dataset ORDER BY region",
        "SELECT SUM(revenue) AS total FROM active_dataset",
    ]
    sql_valid_passes = 0
    for query in sql_valid_cases:
        result = execute_readonly_sql(frame, query)
        if result["row_count"] > 0:
            sql_valid_passes += 1

    sql_blocked_cases = [
        "DELETE FROM active_dataset",
        "SELECT * FROM another_table",
        "SELECT * FROM active_dataset JOIN active_dataset AS other ON TRUE",
        "SELECT * FROM read_csv('private.csv')",
        "SELECT * FROM active_dataset; SELECT 1",
        "SELECT nonexistent FROM active_dataset",
    ]
    sql_blocked_rejections = 0
    for query in sql_blocked_cases:
        try:
            validate_and_bound_sql(query, frame)
        except SQLValidationError:
            sql_blocked_rejections += 1

    valid_accuracy = sql_valid_passes == len(sql_valid_cases)
    blocked_accuracy = sql_blocked_rejections == len(sql_blocked_cases)
    return EvaluationReport(
        tool_cases=len(tool_cases),
        tool_exact_matches=tool_exact_matches,
        tool_exact_accuracy=tool_exact_matches / len(tool_cases),
        ambiguous_cases=len(ambiguous_questions),
        ambiguous_refusals=ambiguous_refusals,
        ambiguous_refusal_rate=ambiguous_refusals / len(ambiguous_questions),
        sql_valid_cases=len(sql_valid_cases),
        sql_valid_passes=sql_valid_passes,
        sql_blocked_cases=len(sql_blocked_cases),
        sql_blocked_rejections=sql_blocked_rejections,
        sql_safety_checks_passed=valid_accuracy and blocked_accuracy,
    )
