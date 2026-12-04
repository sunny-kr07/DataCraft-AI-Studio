from __future__ import annotations

import math
import re
from typing import Any, Literal

import numpy as np
import pandas as pd

from app.analytics import _numeric_series
from app.profiling import infer_column_type, _json_value

MAX_INSIGHTS = 12
MAX_GROUPS = 6
MAX_TREND_POINTS = 24
MAX_ANOMALY_COLUMNS = 5

MeasureKind = Literal["revenue", "profit", "cost", "quantity", "generic"]

MEASURE_TERMS: dict[MeasureKind, tuple[str, ...]] = {
    "revenue": ("revenue", "sales", "turnover", "gmv"),
    "profit": ("profit", "earnings"),
    "cost": ("cost", "cogs", "expense", "spend"),
    "quantity": ("quantity", "units", "qty", "orders", "order count"),
    "generic": (),
}

SEGMENT_TERMS = (
    "region",
    "country",
    "state",
    "city",
    "customer",
    "segment",
    "product",
    "category",
    "channel",
    "store",
    "market",
)


def _column_name(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", name.casefold()).strip()


def _matching_measure(
    frame: pd.DataFrame, kind: MeasureKind
) -> str | None:
    numeric = [
        str(column)
        for column in frame.columns
        if infer_column_type(frame[column]) in ("integer", "number")
    ]
    terms = MEASURE_TERMS[kind]
    term_tokens = [term.split() for term in terms]
    for column in numeric:
        column_tokens = _column_name(column).split()
        if any(
            column_tokens[index : index + len(term)] == term
            for term in term_tokens
            for index in range(len(column_tokens) - len(term) + 1)
        ):
            return column
    return None


def _finite_number(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _json_safe(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    return _json_value(value)


def _metric(
    evidence_id: str,
    label: str,
    value: Any,
    unit: str | None = None,
    note: str | None = None,
) -> dict[str, Any]:
    return {
        "id": evidence_id,
        "label": label,
        "value": _json_safe(value),
        "unit": unit,
        "note": note,
    }


def _insight(
    insight_id: str,
    category: str,
    title: str,
    severity: str,
    summary: str,
    method: str,
    source_columns: list[str],
    metrics: list[dict[str, Any]],
    chart: dict[str, Any] | None = None,
) -> dict[str, Any]:
    evidence_metrics = [
        {**metric, "id": f"{insight_id}:{metric['id']}"}
        for metric in metrics
    ]
    return {
        "id": insight_id,
        "category": category,
        "title": title,
        "severity": severity,
        "summary": summary,
        "method": method,
        "source_columns": source_columns,
        "metrics": evidence_metrics,
        "chart": chart,
        "explanation": None,
        "recommendation": None,
        "evidence_ids": [metric["id"] for metric in evidence_metrics],
    }


def _period_values(
    frame: pd.DataFrame, date_column: str, measure_column: str
) -> list[dict[str, Any]]:
    dates = pd.to_datetime(frame[date_column], errors="coerce", utc=True)
    values = _numeric_series(frame[measure_column])
    working = pd.DataFrame({"date": dates, "value": values}).dropna()
    if working.empty:
        return []
    working["period"] = working["date"].dt.strftime("%Y-%m")
    grouped = working.groupby("period", sort=True)["value"].sum()
    return [
        {"label": str(period), "value": _json_value(value)}
        for period, value in grouped.tail(MAX_TREND_POINTS).items()
        if _finite_number(value) is not None
    ]


def _trend_insight(
    frame: pd.DataFrame, date_column: str, measure_column: str
) -> dict[str, Any] | None:
    points = _period_values(frame, date_column, measure_column)
    if len(points) < 2:
        return None
    first = _finite_number(points[0]["value"])
    last = _finite_number(points[-1]["value"])
    if first is None or last is None:
        return None
    difference = last - first
    percent_change = (difference / abs(first) * 100) if first != 0 else None
    direction = "increased" if difference > 0 else "decreased" if difference < 0 else "was unchanged"
    severity = "high" if percent_change is not None and percent_change <= -20 else "medium" if difference != 0 else "low"
    metrics = [
        _metric("trend_first_period", f"{points[0]['label']} total", first),
        _metric("trend_last_period", f"{points[-1]['label']} total", last),
        _metric("trend_change", "Change", difference),
    ]
    if percent_change is not None:
        metrics.append(
            _metric("trend_change_percent", "Change", round(percent_change, 2), "%")
        )
    return _insight(
        "business-trend",
        "trend",
        f"{measure_column} trend",
        severity,
        f"{measure_column} {direction} by {difference:,.4g} between the first and last available months in the active data. This descriptive comparison does not establish a cause.",
        "Monthly sums of valid date and numeric pairs; first-to-last comparison.",
        [date_column, measure_column],
        metrics,
        {
            "type": "line",
            "x_label": "Month",
            "y_label": f"Sum of {measure_column}",
            "points": points,
        },
    )


def _segment_insight(
    frame: pd.DataFrame, segment_column: str, measure_column: str
) -> dict[str, Any] | None:
    segment = frame[segment_column]
    if segment.nunique(dropna=True) < 2:
        return None
    values = _numeric_series(frame[measure_column])
    grouped = (
        pd.DataFrame({"segment": segment, "value": values})
        .dropna()
        .groupby("segment", observed=True)["value"]
        .sum()
        .sort_values(ascending=False, kind="mergesort")
    )
    if len(grouped) < 2:
        return None
    points = [
        {"label": str(_json_value(name)), "value": _json_value(value)}
        for name, value in grouped.head(MAX_GROUPS).items()
        if _finite_number(value) is not None
    ]
    if len(points) < 2:
        return None
    total = _finite_number(grouped.sum())
    top_value = _finite_number(grouped.iloc[0])
    has_nonnegative_values = bool(grouped.ge(0).all())
    top_share = (
        top_value / total * 100
        if has_nonnegative_values
        and total is not None
        and total > 0
        and top_value is not None
        else None
    )
    metrics = [
        _metric("segment_top", f"Highest {segment_column}", points[0]["label"]),
        _metric("segment_top_value", f"{measure_column} for highest {segment_column}", points[0]["value"]),
        _metric("segment_count", "Segments compared", len(grouped), "segments"),
    ]
    if top_share is not None:
        metrics.append(_metric("segment_top_share", "Share of net total", round(top_share, 2), "%"))
    severity = "high" if top_share is not None and top_share >= 70 else "medium" if top_share is not None and top_share >= 50 else "low"
    return _insight(
        f"segment-{re.sub(r'[^a-z0-9]+', '-', segment_column.casefold()).strip('-')}",
        "segment",
        f"{measure_column} by {segment_column}",
        severity,
        f"The highest {segment_column} by summed {measure_column} is {points[0]['label']}; values are compared across {len(grouped)} groups.",
        "Sum of non-missing numeric values grouped by the selected category.",
        [segment_column, measure_column],
        metrics,
        {
            "type": "bar",
            "x_label": segment_column,
            "y_label": f"Sum of {measure_column}",
            "points": points,
        },
    )


def _quality_insight(frame: pd.DataFrame) -> dict[str, Any]:
    total_cells = len(frame) * len(frame.columns)
    missing_count = int(frame.isna().sum().sum())
    missing_percent = missing_count / total_cells * 100 if total_cells else 0.0
    duplicate_count = int(frame.duplicated().sum())
    duplicate_percent = duplicate_count / len(frame) * 100 if len(frame) else 0.0
    severity = (
        "high" if missing_percent >= 20 or duplicate_percent >= 10
        else "medium" if missing_count or duplicate_count
        else "low"
    )
    return _insight(
        "data-quality",
        "quality",
        "Data quality review",
        severity,
        f"{missing_count:,} missing cells ({missing_percent:.2f}%) and {duplicate_count:,} exact duplicate rows ({duplicate_percent:.2f}% of rows) were found.",
        "Direct missing-cell and exact-row-duplicate counts.",
        [],
        [
            _metric("missing_cells", "Missing cells", missing_count, "cells"),
            _metric("missing_percent", "Missing cells", round(missing_percent, 2), "%"),
            _metric("duplicate_rows", "Exact duplicate rows", duplicate_count, "rows"),
            _metric("duplicate_percent", "Duplicate rows", round(duplicate_percent, 2), "%"),
        ],
    )


def _anomaly_insights(frame: pd.DataFrame) -> list[dict[str, Any]]:
    numeric = [
        str(column)
        for column in frame.columns
        if infer_column_type(frame[column]) in ("integer", "number")
    ][:MAX_ANOMALY_COLUMNS]
    insights: list[dict[str, Any]] = []
    for column in numeric:
        values = _numeric_series(frame[column]).dropna()
        if len(values) < 4:
            continue
        q1 = float(values.quantile(0.25))
        q3 = float(values.quantile(0.75))
        spread = q3 - q1
        low, high = q1 - 1.5 * spread, q3 + 1.5 * spread
        mask = _numeric_series(frame[column]).lt(low) | _numeric_series(frame[column]).gt(high)
        count = int(mask.sum())
        if not count:
            continue
        ratio = count / len(values) * 100
        severity = "high" if ratio >= 5 else "medium" if ratio >= 1 else "low"
        outliers = _numeric_series(frame[column])[mask]
        examples = [
            {"row": int(index) + 1, "value": _json_value(value)}
            for index, value in outliers.head(3).items()
        ]
        insights.append(
            _insight(
                f"outlier-{re.sub(r'[^a-z0-9]+', '-', column.casefold()).strip('-')}",
                "anomaly",
                f"Review unusual {column} values",
                severity,
                f"{count:,} of {len(values):,} non-missing values fall outside the 1.5×IQR review bounds. This flags unusual values; it does not establish an error or cause.",
                "Tukey 1.5×IQR rule; candidates only.",
                [column],
                [
                    _metric("outlier_count", "IQR candidates", count, "values"),
                    _metric("outlier_share", "Share of non-missing values", round(ratio, 2), "%"),
                    _metric("outlier_lower", "Lower review bound", low),
                    _metric("outlier_upper", "Upper review bound", high),
                    _metric("outlier_examples", "Example row/value pairs", examples),
                ],
            )
        )
    return insights


def build_business_insights(frame: pd.DataFrame) -> dict[str, Any]:
    insights: list[dict[str, Any]] = [_quality_insight(frame)]
    numeric_columns = [
        str(column)
        for column in frame.columns
        if infer_column_type(frame[column]) in ("integer", "number")
    ]

    revenue_column = _matching_measure(frame, "revenue")
    profit_column = _matching_measure(frame, "profit")
    cost_column = _matching_measure(frame, "cost")
    quantity_column = _matching_measure(frame, "quantity")
    primary_measure = revenue_column or (numeric_columns[0] if numeric_columns else None)

    for kind, column in (
        ("revenue", revenue_column),
        ("profit", profit_column),
        ("cost", cost_column),
        ("quantity", quantity_column),
    ):
        if column is None:
            continue
        values = _numeric_series(frame[column]).dropna()
        if values.empty:
            continue
        total = _finite_number(values.sum())
        mean = _finite_number(values.mean())
        if total is None or mean is None:
            continue
        display_kind = "Revenue" if kind == "revenue" else "Profit" if kind == "profit" else "Cost" if kind == "cost" else "Quantity / order volume"
        metrics = [
            _metric(f"{kind}_total", f"Total {display_kind}", total),
            _metric(f"{kind}_average", f"Average {display_kind} per populated row", mean),
            _metric(f"{kind}_count", f"Rows with {column}", int(values.count()), "rows"),
        ]
        insights.append(
            _insight(
                f"kpi-{kind}",
                "kpi",
                f"{display_kind} overview",
                "low",
                f"Calculated {display_kind.casefold()} totals and per-row averages from {int(values.count()):,} non-missing values in {column}.",
                "Pandas sum and mean over finite numeric values; missing values excluded.",
                [column],
                metrics,
            )
        )

    if revenue_column and profit_column:
        revenue = _numeric_series(frame[revenue_column]).sum(min_count=1)
        profit = _numeric_series(frame[profit_column]).sum(min_count=1)
        revenue_value = _finite_number(revenue)
        profit_value = _finite_number(profit)
        if revenue_value not in (None, 0) and profit_value is not None:
            margin = profit_value / revenue_value * 100
            if math.isfinite(margin):
                insights.append(
                    _insight(
                        "profitability-margin",
                        "profitability",
                        "Aggregate profit margin",
                        "low" if margin >= 0 else "high",
                        f"Aggregate profit is {margin:.2f}% of aggregate revenue using paired column totals; this is a dataset-level ratio, not a causal explanation.",
                        "Sum of profit divided by sum of revenue, multiplied by 100.",
                        [revenue_column, profit_column],
                        [
                            _metric("profit_total", "Total profit", profit_value),
                            _metric("revenue_total_for_margin", "Total revenue", revenue_value),
                            _metric("profit_margin_percent", "Aggregate profit margin", round(margin, 2), "%"),
                        ],
                    )
                )
    elif revenue_column and cost_column:
        revenue = _numeric_series(frame[revenue_column]).sum(min_count=1)
        cost = _numeric_series(frame[cost_column]).sum(min_count=1)
        revenue_value = _finite_number(revenue)
        cost_value = _finite_number(cost)
        if revenue_value not in (None, 0) and cost_value is not None:
            margin = (revenue_value - cost_value) / revenue_value * 100
            if math.isfinite(margin):
                insights.append(
                    _insight(
                        "profitability-estimate",
                        "profitability",
                        "Revenue less recorded costs",
                        "low" if margin >= 0 else "high",
                        f"Revenue less recorded costs is {margin:.2f}% of recorded revenue; this is only an estimate based on the named columns and may omit other costs.",
                        "Sum of revenue less sum of cost, divided by sum of revenue.",
                        [revenue_column, cost_column],
                        [
                            _metric("estimated_profit", "Revenue less recorded costs", revenue_value - cost_value),
                            _metric("revenue_total", "Total revenue", revenue_value),
                            _metric("cost_total", "Total recorded costs", cost_value),
                            _metric("estimated_margin_percent", "Estimated margin", round(margin, 2), "%"),
                        ],
                    )
                )

    if not any((revenue_column, profit_column, cost_column, quantity_column)) and numeric_columns:
        generic_column = numeric_columns[0]
        values = _numeric_series(frame[generic_column]).dropna()
        if not values.empty:
            insights.append(
                _insight(
                    "kpi-numeric-overview",
                    "kpi",
                    f"{generic_column} overview",
                    "low",
                    f"Computed the total and average for {generic_column}; the column name does not identify a specific business KPI.",
                    "Pandas sum and mean over finite numeric values; missing values excluded.",
                    [generic_column],
                    [
                        _metric("generic_total", f"Total {generic_column}", _finite_number(values.sum())),
                        _metric("generic_average", f"Average {generic_column}", _finite_number(values.mean())),
                        _metric("generic_count", f"Rows with {generic_column}", int(values.count()), "rows"),
                    ],
                )
            )

    date_columns = [
        str(column)
        for column in frame.columns
        if infer_column_type(frame[column]) == "datetime"
        or any(term in _column_name(str(column)) for term in ("date", "time", "timestamp"))
    ]
    if primary_measure:
        for date_column in date_columns[:1]:
            trend = _trend_insight(frame, date_column, primary_measure)
            if trend:
                insights.append(trend)

        candidates = [
            str(column) for column in frame.columns
            if any(term in _column_name(str(column)) for term in SEGMENT_TERMS)
            and column not in {primary_measure, *date_columns}
        ]
        for segment_column in candidates[:4]:
            grouped = _segment_insight(frame, segment_column, primary_measure)
            if grouped:
                insights.append(grouped)

    insights.extend(_anomaly_insights(frame))
    insights = insights[:MAX_INSIGHTS]
    return {
        "row_count": int(len(frame)),
        "column_count": int(len(frame.columns)),
        "insights": insights,
        "narrative_generated": False,
        "limitations": [
            "These are descriptive patterns in the active dataset; they do not prove causes or predict future outcomes.",
            "Missing values are excluded from numeric calculations. Review flagged IQR values; they are candidates, not confirmed errors.",
        ],
    }
