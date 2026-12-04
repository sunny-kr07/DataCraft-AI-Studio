from __future__ import annotations

from typing import Any

import pandas as pd


OperationType = str
ALLOWED_OPERATIONS = {"fill_missing", "drop_duplicates", "trim_whitespace"}


def build_proposals(frame: pd.DataFrame) -> list[dict[str, Any]]:
    proposals: list[dict[str, Any]] = []
    for column in frame.columns:
        series = frame[column]
        missing_count = int(series.isna().sum())
        if missing_count:
            if pd.api.types.is_numeric_dtype(series.dtype):
                strategy = "median"
            elif pd.api.types.is_bool_dtype(series.dtype):
                strategy = "mode"
            else:
                strategy = "mode"
            if series.notna().any():
                proposals.append(
                    {
                        "operation_type": "fill_missing",
                        "column_name": str(column),
                        "parameters": {"strategy": strategy},
                        "rows_affected": missing_count,
                        "cells_affected": missing_count,
                    }
                )

        if pd.api.types.is_object_dtype(series.dtype) or pd.api.types.is_string_dtype(
            series.dtype
        ):
            trimmed = series.map(
                lambda value: isinstance(value, str) and value != value.strip()
            )
            affected = int(trimmed.sum())
            if affected:
                proposals.append(
                    {
                        "operation_type": "trim_whitespace",
                        "column_name": str(column),
                        "parameters": {},
                        "rows_affected": affected,
                        "cells_affected": affected,
                    }
                )

    duplicates = int(frame.duplicated().sum())
    if duplicates:
        proposals.append(
            {
                "operation_type": "drop_duplicates",
                "column_name": None,
                "parameters": {},
                "rows_affected": duplicates,
                "cells_affected": duplicates * len(frame.columns),
            }
        )
    return proposals


def apply_operation(
    frame: pd.DataFrame,
    operation_type: OperationType,
    column_name: str | None,
    parameters: dict[str, Any],
) -> tuple[pd.DataFrame, int, int]:
    if operation_type not in ALLOWED_OPERATIONS:
        raise ValueError("Unsupported cleaning operation.")
    if operation_type == "drop_duplicates":
        rows_affected = int(frame.duplicated().sum())
        cleaned = frame.drop_duplicates(keep="first").copy()
        return cleaned, rows_affected, rows_affected * len(frame.columns)
    if column_name is None or column_name not in frame.columns:
        raise ValueError("Cleaning operation references an unknown column.")

    series = frame[column_name]
    if operation_type == "fill_missing":
        missing_count = int(series.isna().sum())
        strategy = parameters.get("strategy")
        if strategy == "median":
            fill_value = pd.to_numeric(series, errors="coerce").median()
        elif strategy == "mode":
            modes = series.dropna().mode()
            if modes.empty:
                raise ValueError("This column has no values to use for filling.")
            fill_value = modes.iloc[0]
        else:
            raise ValueError("Unsupported missing-value strategy.")
        if pd.isna(fill_value):
            raise ValueError("This column has no valid value to use for filling.")
        cleaned = frame.copy()
        cleaned[column_name] = series.fillna(fill_value)
        return cleaned, missing_count, missing_count

    if operation_type == "trim_whitespace":
        trimmed = series.map(
            lambda value: isinstance(value, str) and value != value.strip()
        )
        affected = int(trimmed.sum())
        if not (pd.api.types.is_object_dtype(series.dtype) or pd.api.types.is_string_dtype(series.dtype)):
            raise ValueError("Whitespace trimming only applies to text columns.")
        cleaned = frame.copy()
        cleaned[column_name] = series.map(
            lambda value: value.strip() if isinstance(value, str) else value
        )
        return cleaned, affected, affected
    raise ValueError("Unsupported cleaning operation.")
