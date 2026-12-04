from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd


def _json_value(value: Any) -> Any:
    if pd.isna(value):
        return None
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating,)):
        return float(value)
    if isinstance(value, (np.bool_,)):
        return bool(value)
    if isinstance(value, (pd.Timestamp,)):
        return value.isoformat()
    return value


def infer_column_type(series: pd.Series) -> str:
    if pd.api.types.is_bool_dtype(series.dtype):
        return "boolean"
    if pd.api.types.is_integer_dtype(series.dtype):
        return "integer"
    if pd.api.types.is_float_dtype(series.dtype):
        return "number"
    if pd.api.types.is_datetime64_any_dtype(series.dtype):
        return "datetime"
    return "text"


def infer_column_role(name: str, series: pd.Series, column_type: str) -> str:
    normalized_name = name.casefold().replace("_", " ").replace("-", " ")
    if column_type == "datetime" or any(
        word in normalized_name for word in ("date", "time", "timestamp")
    ):
        return "date"
    if column_type in ("integer", "number") and any(
        word in normalized_name
        for word in ("revenue", "sales", "amount", "price", "cost", "total")
    ):
        return "measure"
    if column_type in ("integer", "number"):
        return "numeric"
    if series.nunique(dropna=True) <= min(20, max(2, len(series) // 10)):
        return "category"
    return "text"


def profile_dataframe(frame: pd.DataFrame) -> dict[str, Any]:
    row_count, column_count = frame.shape
    total_cells = row_count * column_count
    missing_cells = int(frame.isna().sum().sum())
    duplicate_rows = int(frame.duplicated().sum())
    columns: list[dict[str, Any]] = []

    for name in frame.columns:
        series = frame[name]
        column_type = infer_column_type(series)
        column: dict[str, Any] = {
            "name": str(name),
            "inferred_type": column_type,
            "role": infer_column_role(str(name), series, column_type),
            "missing_count": int(series.isna().sum()),
            "missing_percent": round(float(series.isna().mean() * 100), 2),
            "distinct_count": int(series.nunique(dropna=True)),
            "sample_values": [
                _json_value(value)
                for value in series.dropna().head(3).tolist()
            ],
        }

        if column_type in ("integer", "number"):
            numeric = pd.to_numeric(series, errors="coerce").replace(
                [np.inf, -np.inf], np.nan
            ).dropna()
            if not numeric.empty:
                column["statistics"] = {
                    "min": _json_value(numeric.min()),
                    "max": _json_value(numeric.max()),
                    "mean": round(float(numeric.mean()), 4),
                    "median": _json_value(numeric.median()),
                }
        elif column_type == "text":
            modes = series.dropna().mode()
            if not modes.empty:
                column["most_common"] = _json_value(modes.iloc[0])

        columns.append(column)

    return {
        "row_count": row_count,
        "column_count": column_count,
        "missing_cells": missing_cells,
        "missing_percent": (
            round(missing_cells / total_cells * 100, 2) if total_cells else 0.0
        ),
        "duplicate_rows": duplicate_rows,
        "columns": columns,
    }


def dataframe_preview(
    frame: pd.DataFrame, limit: int, offset: int
) -> dict[str, Any]:
    preview = frame.iloc[offset : offset + limit]
    rows = [
        {str(key): _json_value(value) for key, value in row.items()}
        for row in preview.to_dict(orient="records")
    ]
    return {
        "columns": [str(column) for column in frame.columns],
        "rows": rows,
        "row_count": len(frame),
        "limit": limit,
        "offset": offset,
    }
