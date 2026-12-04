from __future__ import annotations

import math
import threading
from datetime import date, datetime, time
from decimal import Decimal
from typing import Any

import duckdb
import numpy as np
import pandas as pd
import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError

MAX_SQL_CHARS = 4000
MAX_RESULT_ROWS = 500
QUERY_TIMEOUT_SECONDS = 5
QUERY_MEMORY_LIMIT = "256MB"
SAFE_FUNCTIONS = {
    "ABS",
    "AVG",
    "COALESCE",
    "CORR",
    "COUNT",
    "LOWER",
    "MAX",
    "MEAN",
    "MEDIAN",
    "MIN",
    "ROUND",
    "STDDEV_POP",
    "STDDEV_SAMP",
    "SUM",
    "UPPER",
    "VAR_POP",
    "VAR_SAMP",
}


class SQLValidationError(ValueError):
    pass


class SQLExecutionError(RuntimeError):
    pass


def _column_map(frame: pd.DataFrame) -> dict[str, str]:
    mapping: dict[str, str] = {}
    for column in frame.columns:
        name = str(column)
        key = name.casefold()
        if key in mapping:
            raise SQLValidationError(
                "SQL mode is unavailable because column names are ambiguous by case."
            )
        mapping[key] = name
    return mapping


def validate_and_bound_sql(
    sql: str, frame: pd.DataFrame, max_rows: int = MAX_RESULT_ROWS
) -> str:
    if not isinstance(sql, str) or not sql.strip():
        raise SQLValidationError("The SQL proposal is empty.")
    if len(sql) > MAX_SQL_CHARS:
        raise SQLValidationError("The SQL proposal exceeds the allowed length.")
    if not 1 <= max_rows <= MAX_RESULT_ROWS:
        raise SQLValidationError("The SQL result limit is invalid.")

    try:
        statements = sqlglot.parse(sql, read="duckdb")
    except ParseError as exc:
        raise SQLValidationError("The SQL proposal could not be parsed safely.") from exc
    if len(statements) != 1 or statements[0] is None:
        raise SQLValidationError("Only one SQL statement is allowed.")
    query = statements[0]
    if not isinstance(query, exp.Select):
        raise SQLValidationError("Only read-only SELECT queries are allowed.")
    if query.args.get("with_") is not None:
        raise SQLValidationError("Common table expressions are not allowed.")
    if query.args.get("joins"):
        raise SQLValidationError("Joins are not allowed in SQL mode.")
    if any(
        isinstance(node, (exp.Subquery, exp.Union, exp.Intersect, exp.Except))
        for node in query.walk()
    ):
        raise SQLValidationError("Nested queries and set operations are not allowed.")

    tables = list(query.find_all(exp.Table))
    if (
        len(tables) != 1
        or tables[0].name.casefold() != "active_dataset"
        or tables[0].db
        or tables[0].catalog
    ):
        raise SQLValidationError(
            "The query must read only from the active_dataset table."
        )
    table_alias = tables[0].alias
    allowed_qualifiers = {"active_dataset"}
    if table_alias:
        allowed_qualifiers.add(table_alias.casefold())

    columns = _column_map(frame)
    output_aliases = {
        expression.alias.casefold()
        for expression in query.expressions
        if isinstance(expression, exp.Alias) and expression.alias
    }
    ordering_aliases = {
        column.name.casefold()
        for clause_name in ("group", "order")
        if (clause := query.args.get(clause_name)) is not None
        for column in clause.find_all(exp.Column)
        if column.name.casefold() in output_aliases
    }
    for column in query.find_all(exp.Column):
        if column.is_star:
            continue
        if (
            column.name.casefold() not in columns
            and column.name.casefold() not in ordering_aliases
        ):
            raise SQLValidationError(
                f"The query references a column that is not in this dataset: {column.name}."
            )
        if column.table and column.table.casefold() not in allowed_qualifiers:
            raise SQLValidationError("The query uses an unsupported table qualifier.")

    for table in tables:
        if not isinstance(table.this, exp.Identifier):
            raise SQLValidationError("Table functions are not allowed in SQL mode.")
    for function in query.find_all(exp.Func):
        if function.sql_name().upper() not in SAFE_FUNCTIONS:
            raise SQLValidationError(
                f"The SQL function '{function.sql_name()}' is not allowed."
            )

    limit = query.args.get("limit")
    if limit is None:
        query.set(
            "limit",
            exp.Limit(expression=exp.Literal.number(str(max_rows + 1))),
        )
    else:
        expression = limit.expression
        if not isinstance(expression, exp.Literal) or not expression.is_int:
            raise SQLValidationError("The LIMIT must be a positive integer literal.")
        if int(expression.this) > max_rows + 1:
            limit.set("expression", exp.Literal.number(str(max_rows + 1)))

    return query.sql(dialect="duckdb")


def _json_value(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, (np.bool_, bool)):
        return bool(value)
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating, float)):
        return float(value) if math.isfinite(float(value)) else None
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    if isinstance(value, (str, int)):
        return value
    return str(value)


def execute_readonly_sql(
    frame: pd.DataFrame, sql: str, timeout_seconds: int = QUERY_TIMEOUT_SECONDS
) -> dict[str, Any]:
    bounded_sql = validate_and_bound_sql(sql, frame)
    if not 1 <= timeout_seconds <= 30:
        raise SQLExecutionError("The SQL timeout must be between 1 and 30 seconds.")

    connection: duckdb.DuckDBPyConnection | None = None
    timer: threading.Timer | None = None
    timed_out = threading.Event()
    try:
        connection = duckdb.connect(
            database=":memory:",
            config={
                "enable_external_access": "false",
                "memory_limit": QUERY_MEMORY_LIMIT,
                "threads": "1",
            },
        )
        connection.register("active_dataset", frame)

        def interrupt_query() -> None:
            timed_out.set()
            if connection is not None:
                connection.interrupt()

        timer = threading.Timer(timeout_seconds, interrupt_query)
        timer.daemon = True
        timer.start()
        cursor = connection.execute(bounded_sql)
        column_names = [description[0] for description in cursor.description or []]
        rows = cursor.fetchmany(MAX_RESULT_ROWS + 1)
        truncated = len(rows) > MAX_RESULT_ROWS
        rows = rows[:MAX_RESULT_ROWS]
        return {
            "columns": column_names,
            "rows": [
                {name: _json_value(value) for name, value in zip(column_names, row)}
                for row in rows
            ],
            "row_count": len(rows),
            "truncated": truncated,
            "executed_sql": bounded_sql,
        }
    except SQLValidationError:
        raise
    except duckdb.Error as exc:
        if timed_out.is_set():
            raise SQLExecutionError(
                f"SQL execution exceeded the {timeout_seconds}-second limit."
            ) from exc
        raise SQLExecutionError(
            "The validated SQL could not be executed against the active dataset."
        ) from exc
    except (OverflowError, TypeError, ValueError) as exc:
        if timed_out.is_set():
            raise SQLExecutionError(
                f"SQL execution exceeded the {timeout_seconds}-second limit."
            ) from exc
        raise SQLExecutionError(
            "The SQL result could not be safely serialized."
        ) from exc
    finally:
        if timer is not None:
            timer.cancel()
        if connection is not None:
            connection.close()


def answer_for_sql_result(result: dict[str, Any]) -> str:
    row_count = result["row_count"]
    if result["truncated"]:
        return (
            f"The validated SQL query returned at least {row_count:,} rows; "
            f"the displayed result is limited to {MAX_RESULT_ROWS:,} rows."
        )
    rows = result["rows"]
    if row_count == 1 and rows:
        cells = list(rows[0].items())[:5]
        summary = "; ".join(
            f"{name} = {_format_result_value(value)}" for name, value in cells
        )
        return f"The SQL query computed one result row: {summary}."
    return f"The validated SQL query returned {row_count:,} result rows."


def _format_result_value(value: Any) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, (int, float)):
        return f"{value:,.8g}" if math.isfinite(float(value)) else "NULL"
    text = " ".join(str(value).split())
    return text if len(text) <= 120 else f"{text[:117]}..."
