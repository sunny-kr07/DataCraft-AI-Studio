import pandas as pd
import pytest
from fastapi import HTTPException

from app.analytics import analytics_summary, build_chart, detect_iqr_anomalies


@pytest.fixture
def frame() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "region": ["West", "East", "East", "West"],
            "revenue": [10, 20, 20, 100],
            "orders": [1, 2, 2, 10],
            "order_date": ["2025-01-01", "2025-01-02", "2025-01-02", "2025-01-04"],
        }
    )


def test_summary_uses_deterministic_statistics_and_quality_formula(
    frame: pd.DataFrame,
) -> None:
    result = analytics_summary(frame)

    assert result["quality_score"] == 92.5
    assert result["quality_components"]["formula"] == (
        "70% completeness + 30% duplicate-free rows"
    )
    revenue = next(item for item in result["numeric_summary"] if item["column"] == "revenue")
    assert revenue["mean"] == 37.5
    assert revenue["median"] == 20.0
    assert result["correlations"][0]["correlation"] > 0.99
    assert result["chart_recommendations"][0]["chart_type"] == "bar"


def test_bar_chart_aggregates_server_side_and_sorts_largest_group_first(
    frame: pd.DataFrame,
) -> None:
    result = build_chart(frame, "bar", "region", "revenue", "sum", 10)

    assert result["points"] == [{"x": "West", "y": 110}, {"x": "East", "y": 40}]


def test_chart_filter_is_exact_and_validated(frame: pd.DataFrame) -> None:
    filtered = build_chart(
        frame,
        "bar",
        "region",
        "revenue",
        "sum",
        10,
        filter_column="region",
        filter_value="West",
    )

    assert filtered["points"] == [{"x": "West", "y": 110}]
    with pytest.raises(HTTPException, match="not present"):
        build_chart(
            frame,
            "bar",
            "region",
            "revenue",
            "sum",
            10,
            filter_column="region",
            filter_value="Unknown",
        )
    with pytest.raises(HTTPException, match="categorical"):
        build_chart(
            frame,
            "bar",
            "region",
            "revenue",
            "sum",
            10,
            filter_column="revenue",
            filter_value="10",
        )
    with pytest.raises(HTTPException, match="both a filter field"):
        build_chart(
            frame,
            "bar",
            "region",
            "revenue",
            "sum",
            10,
            filter_column="region",
        )


def test_line_chart_parses_dates_and_histogram_returns_bounded_bins(
    frame: pd.DataFrame,
) -> None:
    line = build_chart(frame, "line", "order_date", "revenue", "sum", 10)
    histogram = build_chart(frame, "histogram", "revenue", None, "sum", 10)

    assert len(line["points"]) == 3
    assert line["points"][0]["x"].startswith("2025-01-01")
    assert len(histogram["points"]) <= 10
    assert sum(point["y"] for point in histogram["points"]) == 4


@pytest.mark.parametrize(
    ("chart_type", "x_column", "y_column", "message"),
    [
        ("bar", "revenue", None, "categorical or date"),
        ("scatter", "region", "revenue", "numeric x-axis"),
        ("histogram", "region", None, "numeric x-axis"),
        ("line", "region", "revenue", "date-like x-axis"),
        ("bar", "not_a_column", None, "does not exist"),
    ],
)
def test_chart_rejects_incompatible_or_unknown_columns(
    frame: pd.DataFrame,
    chart_type: str,
    x_column: str,
    y_column: str | None,
    message: str,
) -> None:
    with pytest.raises(HTTPException, match=message):
        build_chart(frame, chart_type, x_column, y_column, "sum", 10)  # type: ignore[arg-type]


def test_iqr_flags_candidates_and_handles_small_columns(frame: pd.DataFrame) -> None:
    result = detect_iqr_anomalies(frame, ["revenue"])

    assert result["columns"][0]["anomaly_count"] == 1
    assert result["columns"][0]["anomalies"][0]["row_number"] == 4
    assert result["columns"][0]["anomalies"][0]["value"] == 100
    assert "not confirmed data errors" in result["note"]
    assert detect_iqr_anomalies(frame.head(3), ["revenue"])["columns"][0][
        "anomaly_count"
    ] == 0


def test_anomaly_detection_rejects_unknown_and_non_numeric_columns(
    frame: pd.DataFrame,
) -> None:
    with pytest.raises(HTTPException, match="does not exist"):
        detect_iqr_anomalies(frame, ["missing"])
    with pytest.raises(HTTPException, match="requires numeric"):
        detect_iqr_anomalies(frame, ["region"])


def test_anomaly_results_are_bounded_and_report_truncation() -> None:
    frame = pd.DataFrame({"value": [0] * 1000 + [100] * 101})

    result = detect_iqr_anomalies(frame, ["value"])["columns"][0]

    assert result["anomaly_count"] == 101
    assert len(result["anomalies"]) == 100
    assert result["truncated"] is True
