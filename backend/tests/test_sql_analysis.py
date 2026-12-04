import pandas as pd
import pytest

from app.sql_analysis import (
    MAX_RESULT_ROWS,
    SQLValidationError,
    answer_for_sql_result,
    execute_readonly_sql,
    validate_and_bound_sql,
)


@pytest.fixture
def frame() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "region": ["West", "East", "East", "West"],
            "revenue": [10, 20, 20, 100],
        }
    )


def test_valid_query_returns_computed_rows_and_adds_limit(frame: pd.DataFrame) -> None:
    result = execute_readonly_sql(
        frame,
        "SELECT region, SUM(revenue) AS total FROM active_dataset "
        "GROUP BY region ORDER BY total DESC",
    )

    assert result["columns"] == ["region", "total"]
    assert result["rows"] == [
        {"region": "West", "total": 110},
        {"region": "East", "total": 40},
    ]
    assert result["row_count"] == 2
    assert result["truncated"] is False
    assert "LIMIT 501" in result["executed_sql"]


def test_query_must_be_single_select_from_the_active_table(frame: pd.DataFrame) -> None:
    invalid_sql = [
        "DELETE FROM active_dataset",
        "CREATE TABLE x AS SELECT * FROM active_dataset",
        "SELECT * FROM active_dataset; SELECT * FROM active_dataset",
        "SELECT * FROM another_table",
        "SELECT * FROM active_dataset JOIN another_table ON TRUE",
        "WITH x AS (SELECT * FROM active_dataset) SELECT * FROM x",
        "SELECT * FROM (SELECT * FROM active_dataset) AS nested",
        "SELECT * FROM active_dataset UNION SELECT * FROM active_dataset",
    ]

    for sql in invalid_sql:
        with pytest.raises(SQLValidationError):
            validate_and_bound_sql(sql, frame)


def test_query_rejects_external_access_functions_and_unknown_columns(
    frame: pd.DataFrame,
) -> None:
    invalid_sql = [
        "SELECT read_csv('secret.csv') FROM active_dataset",
        "SELECT * FROM read_parquet('secret.parquet')",
        "SELECT nonexistent FROM active_dataset",
        "SELECT 1 AS arbitrary, arbitrary FROM active_dataset",
        "SELECT current_setting('memory_limit') FROM active_dataset",
    ]

    for sql in invalid_sql:
        with pytest.raises(SQLValidationError):
            validate_and_bound_sql(sql, frame)


def test_query_limits_are_added_or_clamped_and_dynamic_limits_are_rejected(
    frame: pd.DataFrame,
) -> None:
    default_limit = validate_and_bound_sql(
        "SELECT region FROM active_dataset", frame
    )
    clamped_limit = validate_and_bound_sql(
        "SELECT region FROM active_dataset LIMIT 10000", frame
    )

    assert default_limit.endswith("LIMIT 501")
    assert clamped_limit.endswith("LIMIT 501")
    with pytest.raises(SQLValidationError, match="integer literal"):
        validate_and_bound_sql(
            "SELECT region FROM active_dataset LIMIT revenue", frame
        )


def test_query_uses_active_frame_only_and_bounds_returned_rows() -> None:
    frame = pd.DataFrame({"value": range(MAX_RESULT_ROWS + 25)})

    result = execute_readonly_sql(
        frame, "SELECT value FROM active_dataset ORDER BY value"
    )

    assert result["row_count"] == MAX_RESULT_ROWS
    assert result["truncated"] is True
    assert result["rows"][0]["value"] == 0
    assert result["rows"][-1]["value"] == MAX_RESULT_ROWS - 1


def test_quoted_dataset_column_names_work(frame: pd.DataFrame) -> None:
    renamed = frame.rename(columns={"region": "Sales Region"})
    result = execute_readonly_sql(
        renamed,
        'SELECT "Sales Region", SUM(revenue) AS total '
        "FROM active_dataset GROUP BY 1 ORDER BY total DESC",
    )

    assert result["rows"][0] == {"Sales Region": "West", "total": 110}


def test_scalar_sql_answer_is_derived_from_computed_result() -> None:
    answer = answer_for_sql_result(
        {
            "row_count": 1,
            "truncated": False,
            "rows": [{"sum(revenue)": 60}],
        }
    )

    assert answer == "The SQL query computed one result row: sum(revenue) = 60."
