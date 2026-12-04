import pandas as pd
import pytest

from app.business_insights import build_business_insights


@pytest.fixture
def benchmark_cases():
    return [
        {
            "name": "retail revenue, trend, region, and margin",
            "frame": pd.DataFrame(
                {
                    "order_date": [
                        "2025-01-03",
                        "2025-01-16",
                        "2025-02-02",
                        "2025-02-24",
                        "2025-03-05",
                        "2025-03-21",
                    ],
                    "region": ["West", "East", "West", "East", "West", "East"],
                    "revenue": [100, 50, 80, 60, 40, 70],
                    "profit": [20, 10, 12, 12, 4, 14],
                }
            ),
            "expected_findings": {
                "kpi-revenue",
                "kpi-profit",
                "business-trend",
                "segment-region",
                "profitability-margin",
            },
            "expected_metrics": {
                ("kpi-revenue", "revenue_total"): 400,
                ("kpi-profit", "profit_total"): 72,
                ("business-trend", "trend_change_percent"): -26.67,
                ("segment-region", "segment_top"): "West",
                ("segment-region", "segment_top_value"): 220,
                ("profitability-margin", "profit_margin_percent"): 18,
            },
        },
        {
            "name": "recorded cost-based margin estimate",
            "frame": pd.DataFrame(
                {"sales": [100, 200], "operating_cost": [70, 100]}
            ),
            "expected_findings": {"profitability-estimate"},
            "expected_metrics": {
                ("profitability-estimate", "estimated_profit"): 130,
                ("profitability-estimate", "estimated_margin_percent"): 43.33,
            },
        },
        {
            "name": "generic numeric columns remain generic",
            "frame": pd.DataFrame(
                {"measurement": [2, 4, 6, 8], "group": ["A", "A", "B", "B"]}
            ),
            "expected_findings": {"kpi-numeric-overview"},
            "expected_metrics": {
                ("kpi-numeric-overview", "generic_total"): 20,
            },
            "forbidden_categories": {"trend", "segment", "profitability"},
        },
        {
            "name": "ambiguous amount and income remain unclassified",
            "frame": pd.DataFrame(
                {
                    "discount_amount": [12, 8, 10],
                    "customer_income": [100, 200, 150],
                    "wholesale": [10, 20, 15],
                    "nonprofit_status": [0, 1, 0],
                }
            ),
            "expected_findings": {"kpi-numeric-overview"},
            "expected_metrics": {
                ("kpi-numeric-overview", "generic_total"): 30,
            },
            "forbidden_categories": {"profitability"},
            "forbidden_findings": {"kpi-revenue", "kpi-profit"},
        },
        {
            "name": "IQR candidates are reported for review",
            "frame": pd.DataFrame(
                {"revenue": [10, 11, 12, 13, 14, 1000]}
            ),
            "expected_findings": {"outlier-revenue"},
            "expected_metrics": {
                ("outlier-revenue", "outlier_count"): 1,
                ("outlier-revenue", "outlier_share"): 16.67,
            },
        },
    ]


def _findings_by_id(result):
    return {insight["id"]: insight for insight in result["insights"]}


def _metric_value(insight, metric_id):
    return next(
        metric["value"]
        for metric in insight["metrics"]
        if metric["id"] == f"{insight['id']}:{metric_id}"
    )


@pytest.mark.parametrize(
    "case_name",
    [
        "retail revenue, trend, region, and margin",
        "recorded cost-based margin estimate",
        "generic numeric columns remain generic",
        "ambiguous amount and income remain unclassified",
        "IQR candidates are reported for review",
    ],
)
def test_business_insights_synthetic_benchmark(benchmark_cases, case_name):
    case = next(case for case in benchmark_cases if case["name"] == case_name)
    result = build_business_insights(case["frame"])
    findings = _findings_by_id(result)
    found = case["expected_findings"] & findings.keys()
    recall = len(found) / len(case["expected_findings"])

    assert recall == 1.0, f"{case['name']}: expected findings missing"

    for (insight_id, metric_id), expected in case["expected_metrics"].items():
        actual = _metric_value(findings[insight_id], metric_id)
        if isinstance(expected, (int, float)):
            assert actual == pytest.approx(expected, abs=0.01), (
                f"{case['name']}: {insight_id}.{metric_id}"
            )
        else:
            assert actual == expected, f"{case['name']}: {insight_id}.{metric_id}"

    for forbidden_category in case.get("forbidden_categories", set()):
        assert not any(
            insight["category"] == forbidden_category
            for insight in result["insights"]
        ), f"{case['name']}: unsupported {forbidden_category} finding"

    for forbidden_finding in case.get("forbidden_findings", set()):
        assert forbidden_finding not in findings, (
            f"{case['name']}: unsupported {forbidden_finding} finding"
        )
