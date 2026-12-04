import io

import pytest
from fastapi.testclient import TestClient

from app import main
from app.llm_provider import InsightFollowup, InsightNarrative, ProviderError


@pytest.fixture
def client(tmp_path, monkeypatch):
    data_dir = tmp_path / "insightai"
    monkeypatch.setattr(main, "DATA_DIR", data_dir)
    monkeypatch.setattr(main, "UPLOAD_DIR", data_dir / "uploads")
    monkeypatch.setattr(main, "DATABASE_PATH", data_dir / "insightai.sqlite3")
    with TestClient(main.app) as test_client:
        registration = test_client.post(
            "/api/v1/auth/register",
            json={"email": "analyst@example.test", "password": "a-secure-test-password"},
        )
        assert registration.status_code == 201
        csrf_token = test_client.cookies.get("insightai_csrf")
        assert csrf_token
        test_client.headers["X-CSRF-Token"] = csrf_token
        yield test_client


def _upload_dataset(client):
    response = client.post(
        "/api/v1/datasets",
        files={
            "file": (
                "orders.csv",
                io.BytesIO(
                    b"order_date,region,revenue\n"
                    b"2025-01-03,West,100\n"
                    b"2025-02-02,East,50\n"
                    b"2025-02-18,West,80\n"
                ),
                "text/csv",
            )
        },
    )
    assert response.status_code == 201
    return response.json()["id"]


def test_business_insights_are_deterministic_and_do_not_create_provider(
    client, monkeypatch
):
    dataset_id = _upload_dataset(client)

    def should_not_create_provider():
        raise AssertionError("deterministic insights must not call the AI provider")

    monkeypatch.setattr(
        main, "create_provider_from_environment", should_not_create_provider
    )
    response = client.get(
        f"/api/v1/datasets/{dataset_id}/business-insights"
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["narrative_generated"] is False
    assert payload["narrative_source"] == "deterministic"
    assert payload["provider_warning"] is None
    assert any(item["id"] == "kpi-revenue" for item in payload["insights"])
    assert any(item["id"] == "business-trend" for item in payload["insights"])
    assert response.json()["insights"][0]["metrics"]


def test_business_insights_return_not_found_for_missing_dataset(client):
    response = client.get("/api/v1/datasets/missing/business-insights")
    assert response.status_code == 404


def test_insight_explanations_require_consent_before_provider_access(
    client, monkeypatch
):
    dataset_id = _upload_dataset(client)

    def should_not_create_provider():
        raise AssertionError("provider must not be accessed without consent")

    monkeypatch.setattr(
        main, "create_provider_from_environment", should_not_create_provider
    )
    response = client.post(
        f"/api/v1/datasets/{dataset_id}/business-insights/explanations",
        json={"provider_data_consent": False},
    )

    assert response.status_code == 400
    assert "Consent is required" in response.json()["error"]["message"]


def test_explanation_and_followup_endpoints_return_evidence_backed_results(
    client, monkeypatch
):
    dataset_id = _upload_dataset(client)

    class FakeProvider:
        def explain_business_insights(self, insights):
            return [
                InsightNarrative(
                    insight_id=insight["id"],
                    explanation="This computed pattern may merit review.",
                    recommendation="Compare the underlying periods and source records.",
                    evidence_ids=insight["evidence_ids"][:1],
                )
                for insight in insights
            ]

        def answer_business_insight_followup(self, question, insights):
            assert question == "What explains the revenue change?"
            return InsightFollowup(
                answer="The computed data shows a change but does not establish its cause.",
                evidence_ids=[insights[0]["evidence_ids"][0]],
            )

    monkeypatch.setattr(
        main, "create_provider_from_environment", lambda: FakeProvider()
    )
    explanations = client.post(
        f"/api/v1/datasets/{dataset_id}/business-insights/explanations",
        json={"provider_data_consent": True},
    )
    assert explanations.status_code == 200
    explained_payload = explanations.json()
    assert explained_payload["narrative_generated"] is True
    assert explained_payload["narrative_source"] == "gemini"
    assert all(
        item["explanation"] and item["recommendation"]
        for item in explained_payload["insights"]
    )
    assert all(
        item["evidence_ids"][0] in {
            metric["id"] for metric in item["metrics"]
        }
        for item in explained_payload["insights"]
    )

    followup = client.post(
        f"/api/v1/datasets/{dataset_id}/business-insights/follow-up",
        json={
            "question": "What explains the revenue change?",
            "provider_data_consent": True,
        },
    )
    assert followup.status_code == 200
    assert followup.json()["evidence_ids"]
    assert followup.json()["source"] == "gemini"


def test_insight_provider_timeout_returns_deterministic_evidence_interpretations(
    client, monkeypatch
):
    dataset_id = _upload_dataset(client)

    class FailingProvider:
        def explain_business_insights(self, _insights):
            raise ProviderError("The AI provider did not respond in time.")

        def answer_business_insight_followup(self, _question, _insights):
            raise ProviderError("The AI provider did not respond in time.")

    monkeypatch.setattr(
        main, "create_provider_from_environment", lambda: FailingProvider()
    )
    explanations = client.post(
        f"/api/v1/datasets/{dataset_id}/business-insights/explanations",
        json={"provider_data_consent": True},
    )

    assert explanations.status_code == 200
    body = explanations.json()
    assert body["narrative_generated"] is False
    assert body["narrative_source"] == "deterministic"
    assert "did not respond in time" in body["provider_warning"]
    assert all(
        item["explanation"] == item["summary"]
        and item["recommendation"]
        for item in body["insights"]
    )

    followup = client.post(
        f"/api/v1/datasets/{dataset_id}/business-insights/follow-up",
        json={
            "question": "What is happening with the revenue trend?",
            "provider_data_consent": True,
        },
    )
    assert followup.status_code == 200
    followup_body = followup.json()
    assert followup_body["source"] == "deterministic"
    assert followup_body["evidence_ids"]
    assert "do not establish their causes" in followup_body["answer"]
    assert "did not respond in time" in followup_body["provider_warning"]


def test_followup_requires_consent(client, monkeypatch):
    dataset_id = _upload_dataset(client)

    def should_not_create_provider():
        raise AssertionError("provider must not be accessed without consent")

    monkeypatch.setattr(
        main, "create_provider_from_environment", should_not_create_provider
    )
    response = client.post(
        f"/api/v1/datasets/{dataset_id}/business-insights/follow-up",
        json={
            "question": "Why did revenue fall?",
            "provider_data_consent": False,
        },
    )

    assert response.status_code == 400
    assert "Consent is required" in response.json()["error"]["message"]
