import pandas as pd

from app.profiling import dataframe_preview, profile_dataframe


def test_profile_reports_deterministic_quality_and_numeric_metrics() -> None:
    frame = pd.DataFrame(
        {
            "revenue": [10, 20, 20, 40],
            "region": ["West", "East", "East", None],
            "units": [1, 2, 2, 4],
        }
    )

    profile = profile_dataframe(frame)

    assert profile["row_count"] == 4
    assert profile["column_count"] == 3
    assert profile["missing_cells"] == 1
    assert profile["duplicate_rows"] == 1
    assert profile["columns"][0]["statistics"] == {
        "min": 10,
        "max": 40,
        "mean": 22.5,
        "median": 20.0,
    }
    assert profile["columns"][0]["role"] == "measure"
    assert profile["columns"][1]["missing_percent"] == 25.0


def test_preview_respects_limit_offset_and_serializes_missing_values() -> None:
    frame = pd.DataFrame({"name": ["A", None, "C"], "count": [1, 2, 3]})

    result = dataframe_preview(frame, limit=1, offset=1)

    assert result["columns"] == ["name", "count"]
    assert result["rows"] == [{"name": None, "count": 2}]
    assert result["row_count"] == 3
