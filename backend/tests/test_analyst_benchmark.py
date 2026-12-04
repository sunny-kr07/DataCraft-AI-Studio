import pandas as pd
import pytest

from app.analyst import deterministic_tool_plan, execute_tool


@pytest.fixture
def benchmark_frame() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "region": ["West", "East", "West", "East"],
            "revenue": [100, 50, 80, 70],
            "orders": [10, 5, 8, 7],
            "order_date": [
                "2025-01-03",
                "2025-01-10",
                "2025-02-02",
                "2025-02-18",
            ],
        }
    )


@pytest.mark.parametrize(
    ("question", "expected_action", "expected_fields", "expected_value"),
    [
        (
            "How many rows are in this dataset?",
            "row_count",
            {},
            4,
        ),
        (
            "What is the total revenue?",
            "aggregate",
            {"column": "revenue", "aggregation": "sum"},
            300.0,
        ),
        (
            "Average orders",
            "aggregate",
            {"column": "orders", "aggregation": "mean"},
            7.5,
        ),
        (
            "Show revenue grouped by region",
            "group_aggregate",
            {"column": "revenue", "group_by": "region", "aggregation": "sum"},
            [{"group": "West", "value": 180}, {"group": "East", "value": 120}],
        ),
        (
            "Correlate revenue and orders",
            "correlation",
            {"column": "revenue", "other_column": "orders"},
            1.0,
        ),
        (
            "Summarize order_date",
            "column_summary",
            {"column": "order_date"},
            4,
        ),
    ],
)
def test_analyst_local_routing_benchmark(
    benchmark_frame: pd.DataFrame,
    question: str,
    expected_action: str,
    expected_fields: dict[str, str],
    expected_value: object,
) -> None:
    plan = deterministic_tool_plan(benchmark_frame, question)

    assert plan is not None, f"Question was not routed: {question}"
    assert plan.action == expected_action, f"Wrong tool choice for: {question}"
    for field, expected in expected_fields.items():
        assert getattr(plan, field) == expected

    result = execute_tool(benchmark_frame, plan)
    if expected_action == "row_count":
        actual = result["row_count"]
    elif expected_action == "aggregate":
        actual = result["value"]
    elif expected_action == "group_aggregate":
        actual = result["groups"]
    elif expected_action == "correlation":
        actual = result["coefficient"]
    else:
        actual = result["distinct_count"]
    if isinstance(expected_value, (int, float)):
        assert actual == pytest.approx(expected_value)
    else:
        assert actual == expected_value


@pytest.mark.parametrize(
    "question",
    [
        "Predict next month's revenue",
        "Compare revenue and orders without specifying a measure",
        "Show revenue grouped by region and order_date",
        "How much revenue?",
    ],
)
def test_analyst_local_routing_benchmark_does_not_guess_ambiguous_intent(
    benchmark_frame: pd.DataFrame, question: str
) -> None:
    assert deterministic_tool_plan(benchmark_frame, question) is None
