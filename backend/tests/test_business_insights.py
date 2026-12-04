import pandas as pd
import pytest

from app.business_insights import build_business_insights
from app.llm_provider import (
    INSIGHT_EXPLANATION_MAX_OUTPUT_TOKENS,
    GoogleGenAIProvider,
    ProviderError,
)


def _by_id(response, insight_id):
    return next(
        insight for insight in response["insights"] if insight["id"] == insight_id
    )


def test_business_insights_compute_revenue_profit_trend_and_regional_evidence():
    frame = pd.DataFrame(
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
            "cost": [80, 40, 68, 48, 36, 56],
            "customer_id": ["c1", "c2", "c1", "c3", "c2", "c3"],
        }
    )

    response = build_business_insights(frame)
    insights = response["insights"]
    revenue = _by_id(response, "kpi-revenue")
    trend = _by_id(response, "business-trend")
    regional = _by_id(response, "segment-region")
    profitability = _by_id(response, "profitability-margin")

    assert response["row_count"] == 6
    assert revenue["metrics"][0]["value"] == 400
    assert trend["chart"]["points"] == [
        {"label": "2025-01", "value": 150},
        {"label": "2025-02", "value": 140},
        {"label": "2025-03", "value": 110},
    ]
    assert trend["metrics"][-1]["value"] == -26.67
    assert regional["chart"]["points"] == [
        {"label": "West", "value": 220},
        {"label": "East", "value": 180},
    ]
    assert profitability["metrics"][-1]["value"] == 18.0
    evidence_ids = [
        metric["id"]
        for insight in insights
        for metric in insight["metrics"]
    ]
    assert len(evidence_ids) == len(set(evidence_ids))
    assert all(
        "cause" in insight["summary"].casefold()
        or insight["category"] != "trend"
        for insight in insights
    )


def test_profitability_can_be_estimated_from_named_revenue_and_cost_columns():
    response = build_business_insights(
        pd.DataFrame({"sales": [100, 200], "operating_cost": [70, 100]})
    )
    estimate = _by_id(response, "profitability-estimate")

    assert estimate["metrics"][0]["value"] == 130
    assert estimate["metrics"][-1]["value"] == 43.33
    assert "may omit other costs" in estimate["summary"]


def test_segment_share_is_omitted_when_net_values_can_make_it_misleading():
    response = build_business_insights(
        pd.DataFrame({"region": ["West", "East"], "revenue": [10, -30]})
    )
    regional = _by_id(response, "segment-region")

    assert not any(
        metric["label"] == "Share of net total"
        for metric in regional["metrics"]
    )


def test_generic_numeric_dataset_does_not_get_invented_business_labels():
    response = build_business_insights(
        pd.DataFrame({"measurement": [2, 4, 6, 8], "group": ["A", "A", "B", "B"]})
    )
    generic = _by_id(response, "kpi-numeric-overview")

    assert generic["source_columns"] == ["measurement"]
    assert generic["metrics"][0]["label"] == "Total measurement"
    assert not any(
        insight["category"] in {"profitability", "segment", "trend"}
        for insight in response["insights"]
    )


def test_ambiguous_amount_and_income_columns_are_not_assigned_business_kpis():
    response = build_business_insights(
        pd.DataFrame(
            {
                "discount_amount": [12, 8, 10],
                "customer_income": [100, 200, 150],
                "wholesale": [10, 20, 15],
                "nonprofit_status": [0, 1, 0],
            }
        )
    )

    assert not any(
        insight["id"] in {"kpi-revenue", "kpi-profit", "profitability-margin"}
        for insight in response["insights"]
    )
    assert _by_id(response, "kpi-numeric-overview")["source_columns"] == [
        "discount_amount"
    ]


def test_iqr_candidates_are_labeled_for_review_not_as_errors():
    response = build_business_insights(
        pd.DataFrame({"revenue": [10, 11, 12, 13, 14, 1000]})
    )
    anomaly = _by_id(response, "outlier-revenue")

    assert anomaly["metrics"][0]["value"] == 1
    assert "does not establish an error or cause" in anomaly["summary"]
    assert anomaly["severity"] in {"low", "medium", "high"}


def test_iqr_example_metrics_are_json_serializable():
    response = build_business_insights(
        pd.DataFrame({"revenue": [10, 11, 12, 13, 14, 1000]})
    )
    anomaly = _by_id(response, "outlier-revenue")

    assert anomaly["metrics"][-1]["value"] == [{"row": 6, "value": 1000}]


def test_provider_accepts_citations_only_from_the_supplied_insight():
    provider = GoogleGenAIProvider("test-key", "gemma-test", 10, 0)
    insights = [
        {
            "id": "kpi-revenue",
            "evidence_ids": ["kpi-revenue:revenue_total"],
            "metrics": [{"id": "kpi-revenue:revenue_total", "value": 100}],
        }
    ]
    provider._generate = lambda prompt, **_kwargs: (
        '{"narratives":[{"insight_id":"kpi-revenue",'
        '"explanation":"Review this metric in context.",'
        '"recommendation":"Compare with the relevant reporting period.",'
        '"evidence_ids":["kpi-revenue:revenue_total"]}]}'
    )

    narratives = provider.explain_business_insights(insights)

    assert narratives[0].insight_id == "kpi-revenue"
    assert narratives[0].evidence_ids == ["kpi-revenue:revenue_total"]


def test_provider_explanation_omits_chart_series_and_bounds_generated_text():
    provider = GoogleGenAIProvider("test-key", "gemma-test", 10, 0)
    captured = {}
    insights = [
        {
            "id": "kpi-revenue",
            "title": "Revenue overview",
            "summary": "Revenue was computed from non-missing values.",
            "evidence_ids": ["kpi-revenue:revenue_total"],
            "metrics": [{
                "id": "kpi-revenue:revenue_total",
                "label": "Total revenue",
                "value": 100,
                "unit": None,
                "note": "unused UI detail",
            }],
            "chart": {
                "points": [{"label": "large chart series not needed", "value": 100}]
            },
        }
    ]

    def generate(prompt, **kwargs):
        captured["prompt"] = prompt
        captured.update(kwargs)
        return (
            '{"narratives":[{"insight_id":"kpi-revenue",'
            '"explanation":"Review this metric in context.",'
            '"recommendation":"Compare with the relevant reporting period.",'
            '"evidence_ids":["kpi-revenue:revenue_total"]}]}'
        )

    provider._generate = generate

    provider.explain_business_insights(insights)

    assert "large chart series not needed" not in captured["prompt"]
    assert "unused UI detail" not in captured["prompt"]
    assert captured["max_output_tokens"] == INSIGHT_EXPLANATION_MAX_OUTPUT_TOKENS


def test_provider_rejects_unknown_evidence_citations():
    provider = GoogleGenAIProvider("test-key", "gemma-test", 10, 0)
    insights = [
        {
            "id": "kpi-revenue",
            "evidence_ids": ["kpi-revenue:revenue_total"],
        }
    ]
    provider._generate = lambda prompt, **_kwargs: (
        '{"narratives":[{"insight_id":"kpi-revenue",'
        '"explanation":"Unsupported statement.",'
        '"recommendation":"Take an action.",'
        '"evidence_ids":["invented-metric"]}]}'
    )

    with pytest.raises(ProviderError, match="outside the computed findings"):
        provider.explain_business_insights(insights)


def test_provider_rejects_followup_citations_outside_the_findings():
    provider = GoogleGenAIProvider("test-key", "gemma-test", 10, 0)
    provider._generate = lambda prompt, **_kwargs: (
        '{"answer":"The available evidence does not explain why.",'
        '"evidence_ids":["invented-metric"]}'
    )

    with pytest.raises(ProviderError, match="outside the computed findings"):
        provider.answer_business_insight_followup(
            "Why did revenue fall?",
            [{"id": "kpi-revenue", "evidence_ids": ["kpi-revenue:revenue_total"]}],
        )
