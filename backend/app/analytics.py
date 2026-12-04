from __future__ import annotations

from typing import Any, Literal

import numpy as np
import pandas as pd
from fastapi import HTTPException

from app.profiling import _json_value, infer_column_role, infer_column_type

ChartType = Literal["bar", "line", "scatter", "histogram"]
Aggregation = Literal["sum", "mean", "count"]
MAX_ANALYTICS_COLUMNS = 20
MAX_ANOMALIES_PER_COLUMN = 100


def _numeric_series(series: pd.Series) -> pd.Series:
    return pd.to_numeric(series, errors="coerce").replace(
        [np.inf, -np.inf], np.nan
    )


def analytics_summary(frame: pd.DataFrame) -> dict[str, Any]:
    row_count, column_count = frame.shape
    cell_count = row_count * column_count
    completeness = (
        100.0 - float(frame.isna().sum().sum()) / cell_count * 100
        if cell_count
        else 100.0
    )
    duplicate_free = (
        100.0 - float(frame.duplicated().sum()) / row_count * 100
        if row_count
        else 100.0
    )
    quality_score = round(0.7 * completeness + 0.3 * duplicate_free, 1)

    numeric_columns = [
        str(name)
        for name in frame.columns
        if infer_column_type(frame[name]) in ("integer", "number")
    ][:MAX_ANALYTICS_COLUMNS]
    numeric_summary: list[dict[str, Any]] = []
    for name in numeric_columns:
        values = _numeric_series(frame[name]).dropna()
        if values.empty:
            continue
        numeric_summary.append(
            {
                "column": name,
                "count": int(values.count()),
                "min": _json_value(values.min()),
                "max": _json_value(values.max()),
                "mean": round(float(values.mean()), 4),
                "median": _json_value(values.median()),
                "std": round(float(values.std(ddof=1)), 4) if len(values) > 1 else 0.0,
                "q1": _json_value(values.quantile(0.25)),
                "q3": _json_value(values.quantile(0.75)),
            }
        )

    categorical_summary: list[dict[str, Any]] = []
    for name in frame.columns:
        series = frame[name]
        role = infer_column_role(str(name), series, infer_column_type(series))
        if role not in ("category", "text", "date"):
            continue
        categorical_summary.append(
            {
                "column": str(name),
                "distinct_count": int(series.nunique(dropna=True)),
                "top_values": [
                    {"value": _json_value(value), "count": int(count)}
                    for value, count in series.value_counts(dropna=True).head(100).items()
                ],
                "top_values_truncated": int(series.nunique(dropna=True)) > 100,
            }
        )

    correlations: list[dict[str, Any]] = []
    if len(numeric_columns) >= 2:
        correlation_matrix = frame[numeric_columns].apply(_numeric_series).corr(
            min_periods=3
        )
        for left_index, left in enumerate(numeric_columns):
            for right in numeric_columns[left_index + 1 :]:
                value = correlation_matrix.loc[left, right]
                if pd.notna(value):
                    correlations.append(
                        {
                            "column_a": left,
                            "column_b": right,
                            "correlation": round(float(value), 4),
                        }
                    )
        correlations.sort(
            key=lambda item: abs(item["correlation"]), reverse=True
        )

    recommendations: list[dict[str, str]] = []
    category_columns = [
        item["column"] for item in categorical_summary
        if item["distinct_count"] <= 100
    ]
    if category_columns and numeric_summary:
        recommendations.append(
            {
                "chart_type": "bar",
                "x_column": category_columns[0],
                "y_column": numeric_summary[0]["column"],
                "reason": "Compare a numeric measure across a low-cardinality field.",
            }
        )
    if len(numeric_columns) >= 2:
        recommendations.append(
            {
                "chart_type": "scatter",
                "x_column": numeric_columns[0],
                "y_column": numeric_columns[1],
                "reason": "Inspect the relationship between two numeric fields.",
            }
        )

    return {
        "row_count": row_count,
        "column_count": column_count,
        "quality_score": quality_score,
        "quality_components": {
            "completeness_percent": round(completeness, 1),
            "duplicate_free_percent": round(duplicate_free, 1),
            "formula": "70% completeness + 30% duplicate-free rows",
        },
        "numeric_summary": numeric_summary,
        "categorical_summary": categorical_summary,
        "correlations": correlations[:100],
        "chart_recommendations": recommendations,
    }


def _require_column(frame: pd.DataFrame, name: str) -> pd.Series:
    if name not in frame.columns:
        raise HTTPException(422, f"Column '{name}' does not exist in this dataset.")
    return frame[name]


def build_chart(
    frame: pd.DataFrame,
    chart_type: ChartType,
    x_column: str,
    y_column: str | None,
    aggregation: Aggregation,
    max_points: int,
    filter_column: str | None = None,
    filter_value: str | None = None,
) -> dict[str, Any]:
    if (filter_column is None) != (filter_value is None):
        raise HTTPException(422, "Choose both a filter field and a filter value.")
    if filter_column is not None and filter_value is not None:
        filter_series = _require_column(frame, filter_column)
        filter_role = infer_column_role(
            filter_column, filter_series, infer_column_type(filter_series)
        )
        if filter_role not in ("category", "text", "date"):
            raise HTTPException(422, "Chart filters require a categorical, text, or date field.")
        values = filter_series.astype("string")
        if not values.eq(filter_value).any():
            raise HTTPException(422, "The selected filter value is not present in this dataset.")
        frame = frame.loc[values.eq(filter_value)]

    x = _require_column(frame, x_column)
    y = _require_column(frame, y_column) if y_column is not None else None
    x_type = infer_column_type(x)
    x_role = infer_column_role(x_column, x, x_type)

    if chart_type == "bar":
        if x_role not in ("category", "text", "date"):
            raise HTTPException(422, "Bar charts require a categorical or date x-axis.")
        if y is not None and infer_column_type(y) not in ("integer", "number"):
            raise HTTPException(422, "Bar chart y-axis must be a numeric column.")
        if y is None:
            grouped = frame.groupby(x_column, dropna=False, observed=True).size()
        else:
            values = _numeric_series(y)
            if aggregation == "count":
                grouped = frame.assign(_insightai_value=values).groupby(
                    x_column, dropna=False, observed=True
                )["_insightai_value"].count()
            else:
                grouped = frame.assign(_insightai_value=values).groupby(
                    x_column, dropna=False, observed=True
                )["_insightai_value"].agg(aggregation)
        grouped = grouped.dropna().sort_values(ascending=False)
        group_count = len(grouped)
        grouped = grouped.head(max_points)
        points = [
            {"x": _json_value(key), "y": _json_value(value)}
            for key, value in grouped.items()
        ]
        return {
            "chart_type": chart_type,
            "x_label": x_column,
            "y_label": f"{aggregation} of {y_column}" if y is not None else "Row count",
            "points": points,
            "note": "Showing the largest groups." if group_count > max_points else None,
        }

    if chart_type == "histogram":
        if x_type not in ("integer", "number"):
            raise HTTPException(422, "Histograms require a numeric x-axis.")
        if y_column is not None:
            raise HTTPException(422, "Histograms use one numeric column; omit the y-axis.")
        values = _numeric_series(x).dropna().to_numpy(dtype=float)
        if values.size == 0:
            return {
                "chart_type": chart_type,
                "x_label": x_column,
                "y_label": "Row count",
                "points": [],
                "note": "No numeric values are available to plot.",
            }
        counts, edges = np.histogram(values, bins=min(max_points, 40))
        points = [
            {
                "x": round(float((edges[index] + edges[index + 1]) / 2), 4),
                "y": int(count),
            }
            for index, count in enumerate(counts)
        ]
        return {
            "chart_type": chart_type,
            "x_label": x_column,
            "y_label": "Row count",
            "points": points,
            "note": None,
        }

    if y is None or infer_column_type(y) not in ("integer", "number"):
        raise HTTPException(422, f"{chart_type.title()} charts require a numeric y-axis.")
    numeric_y = _numeric_series(y)
    if chart_type == "scatter":
        if x_type not in ("integer", "number"):
            raise HTTPException(422, "Scatter charts require a numeric x-axis.")
        points_frame = pd.DataFrame(
            {"x": _numeric_series(x), "y": numeric_y}
        ).dropna()
        if len(points_frame) > max_points:
            positions = np.linspace(0, len(points_frame) - 1, max_points, dtype=int)
            points_frame = points_frame.iloc[positions]
            note = f"Deterministic sample of {max_points} points."
        else:
            note = None
        points = [
            {"x": _json_value(row.x), "y": _json_value(row.y)}
            for row in points_frame.itertuples(index=False)
        ]
    else:
        if x_role != "date":
            raise HTTPException(422, "Line charts require a date-like x-axis.")
        dates = pd.to_datetime(x, errors="coerce", utc=True)
        points_frame = pd.DataFrame({"x": dates, "y": numeric_y}).dropna()
        if points_frame.empty:
            raise HTTPException(422, "The selected date column has no parseable values.")
        points_frame = (
            points_frame.groupby("x", as_index=False, sort=True)["y"]
            .agg(aggregation if aggregation != "count" else "count")
        )
        if len(points_frame) > max_points:
            positions = np.linspace(0, len(points_frame) - 1, max_points, dtype=int)
            points_frame = points_frame.iloc[positions]
            note = f"Deterministic sample of {max_points} time points."
        else:
            note = None
        points = [
            {"x": _json_value(row.x), "y": _json_value(row.y)}
            for row in points_frame.itertuples(index=False)
        ]

    return {
        "chart_type": chart_type,
        "x_label": x_column,
        "y_label": y_column,
        "points": points,
        "note": note,
    }


def detect_iqr_anomalies(
    frame: pd.DataFrame, columns: list[str] | None
) -> dict[str, Any]:
    selected = columns or [
        str(name)
        for name in frame.columns
        if infer_column_type(frame[name]) in ("integer", "number")
    ]
    if len(selected) > MAX_ANALYTICS_COLUMNS:
        raise HTTPException(422, f"Choose no more than {MAX_ANALYTICS_COLUMNS} columns.")

    results: list[dict[str, Any]] = []
    for name in selected:
        series = _require_column(frame, name)
        if infer_column_type(series) not in ("integer", "number"):
            raise HTTPException(422, f"Anomaly detection requires numeric columns: '{name}'.")
        values = _numeric_series(series)
        valid = values.dropna()
        if len(valid) < 4:
            results.append(
                {
                    "column": name,
                    "method": "1.5xIQR",
                    "anomaly_count": 0,
                    "truncated": False,
                    "anomalies": [],
                }
            )
            continue
        q1 = float(valid.quantile(0.25))
        q3 = float(valid.quantile(0.75))
        spread = q3 - q1
        lower = q1 - 1.5 * spread
        upper = q3 + 1.5 * spread
        mask = (values < lower) | (values > upper)
        positions = np.flatnonzero(mask.to_numpy())
        anomalies = [
            {
                "row_number": int(position + 1),
                "value": _json_value(values.iloc[position]),
                "lower_bound": round(lower, 4),
                "upper_bound": round(upper, 4),
            }
            for position in positions[:MAX_ANOMALIES_PER_COLUMN]
        ]
        results.append(
            {
                "column": name,
                "method": "1.5xIQR",
                "anomaly_count": int(len(positions)),
                "truncated": len(positions) > MAX_ANOMALIES_PER_COLUMN,
                "anomalies": anomalies,
            }
        )
    return {
        "method": "1.5xIQR",
        "note": "Candidates for review, not confirmed data errors.",
        "columns": results,
    }
