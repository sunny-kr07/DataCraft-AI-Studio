import json

import httpx
import pandas as pd
import pytest

from app.analyst import (
    InvalidToolPlan,
    analyze_auto_question,
    analyze_question,
    analyze_sql_question,
    execute_tool,
    schema_context,
)
from app.llm_provider import GoogleGenAIProvider, ProviderError, ToolPlan


class StaticPlanner:
    model = "test-gemma"

    def __init__(self, plan: ToolPlan, sql: str = "") -> None:
        self.plan = plan
        self.sql = sql
        self.schema: list[dict[str, str]] | None = None
        self.sql_calls = 0

    def select_tool(self, question: str, schema: list[dict[str, str]]) -> ToolPlan:
        self.schema = schema
        return self.plan

    def draft_sql(self, question: str, schema: list[dict[str, str]]) -> str:
        self.sql_calls += 1
        return self.sql


@pytest.fixture
def frame() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "region": ["West", "East", "East", "West"],
            "revenue": [10, 20, 20, 100],
            "orders": [1, 2, 2, 10],
        }
    )


def test_schema_context_contains_no_dataset_cell_values(frame: pd.DataFrame) -> None:
    schema = schema_context(frame)

    assert schema == [
        {"name": "region", "type": "text", "role": "category"},
        {"name": "revenue", "type": "integer", "role": "measure"},
        {"name": "orders", "type": "integer", "role": "numeric"},
    ]
    assert all(value not in json.dumps(schema) for value in ("West", "100", "East"))


@pytest.mark.parametrize(
    ("plan", "expected_fragment"),
    [
        (ToolPlan(action="row_count"), "4 rows"),
        (
            ToolPlan(action="aggregate", column="revenue", aggregation="sum"),
            "150",
        ),
        (
            ToolPlan(
                action="group_aggregate",
                column="revenue",
                group_by="region",
                aggregation="sum",
            ),
            "West",
        ),
        (
            ToolPlan(
                action="correlation",
                column="orders",
                other_column="revenue",
            ),
            "correlation",
        ),
    ],
)
def test_analysis_answer_and_evidence_come_from_deterministic_tools(
    frame: pd.DataFrame, plan: ToolPlan, expected_fragment: str
) -> None:
    response = analyze_question(frame, "Please analyze these data", StaticPlanner(plan))

    assert response["status"] == "answered"
    assert expected_fragment.casefold() in response["answer"].casefold()
    assert response["execution"]["action"] == plan.action
    assert response["evidence"][0]["id"] == "e1"
    assert response["result"]["action"] == plan.action


@pytest.mark.parametrize(
    ("question", "expected_action"),
    [
        ("How many rows are in this dataset?", "row_count"),
        ("What is the average revenue?", "aggregate"),
        ("Show revenue grouped by region", "group_aggregate"),
        ("Summarize region", "column_summary"),
    ],
)
def test_clear_supported_questions_use_local_deterministic_routing(
    frame: pd.DataFrame, question: str, expected_action: str
) -> None:
    class PlannerThatMustNotRun:
        model = "unused"

        def select_tool(self, question, schema):
            raise AssertionError("clear questions should not require a provider")

    response = analyze_question(frame, question, PlannerThatMustNotRun())

    assert response["status"] == "answered"
    assert response["execution"]["mode"] == "deterministic"
    assert response["execution"]["action"] == expected_action
    assert response["evidence"]


def test_provider_failure_falls_back_only_for_a_clear_supported_question(
    frame: pd.DataFrame,
) -> None:
    class FailingPlanner:
        model = "test-gemma"

        def select_tool(self, question, schema):
            raise ProviderError("provider timed out")

    response = analyze_question(
        frame,
        "What is the average revenue?",
        FailingPlanner(),
        local_first=False,
    )

    assert response["status"] == "answered"
    assert response["execution"]["mode"] == "deterministic fallback"
    assert response["result"]["value"] == 37.5
    assert "Gemma was unavailable" in response["warnings"][0]


def test_unsupported_model_tool_plan_falls_back_only_when_intent_is_clear(
    frame: pd.DataFrame,
) -> None:
    planner = StaticPlanner(ToolPlan(action="unsupported"))

    response = analyze_question(
        frame,
        "What is the average revenue?",
        planner,
        local_first=False,
    )

    assert response["status"] == "answered"
    assert response["result"]["value"] == 37.5
    assert response["execution"]["mode"] == "deterministic fallback"
    assert "could not map" in response["warnings"][0]


def test_unclear_question_does_not_get_a_guessed_answer_after_provider_failure(
    frame: pd.DataFrame,
) -> None:
    class FailingPlanner:
        model = "test-gemma"

        def select_tool(self, question, schema):
            raise ProviderError("provider timed out")

    with pytest.raises(ProviderError, match="timed out"):
        analyze_question(frame, "Predict next quarter's revenue", FailingPlanner())


def test_unsupported_or_invalid_plan_does_not_invent_an_answer(
    frame: pd.DataFrame,
) -> None:
    unsupported = analyze_question(
        frame,
        "What will revenue be next year?",
        StaticPlanner(ToolPlan(action="unsupported")),
    )
    invalid = analyze_question(
        frame,
        "How much revenue?",
        StaticPlanner(ToolPlan(action="aggregate", column="secret", aggregation="sum")),
    )

    assert unsupported["status"] == "unsupported"
    assert unsupported["result"] is None
    assert not unsupported["evidence"]
    assert invalid["status"] == "unsupported"
    assert invalid["result"] is None
    assert "did not pass validation" in invalid["warnings"][0]


def test_tool_rejects_non_numeric_and_unsupported_aggregation(
    frame: pd.DataFrame,
) -> None:
    with pytest.raises(InvalidToolPlan):
        execute_tool(
            frame,
            ToolPlan(action="aggregate", column="region", aggregation="sum"),
        )
    with pytest.raises(InvalidToolPlan):
        execute_tool(
            frame,
            ToolPlan(action="aggregate", column="revenue", aggregation="none"),
        )


def test_sql_mode_validates_and_executes_query_with_evidence(frame: pd.DataFrame) -> None:
    planner = StaticPlanner(
        ToolPlan(action="unsupported"),
        "SELECT SUM(revenue) AS total FROM active_dataset",
    )

    response = analyze_sql_question(frame, "What is total revenue?", planner)

    assert response["status"] == "answered"
    assert response["execution"]["mode"] == "sql"
    assert response["result"]["rows"] == [{"total": 150}]
    assert response["evidence"][0]["method"] == "DuckDB"
    assert "LIMIT 501" in response["proposal"]["sql"]


def test_sql_mode_uses_validated_local_template_when_provider_times_out(
    frame: pd.DataFrame,
) -> None:
    class FailingPlanner:
        model = "test-gemma"

        def draft_sql(self, question, schema):
            raise ProviderError("provider timed out")

    response = analyze_sql_question(
        frame, "What is the total revenue?", FailingPlanner()
    )

    assert response["status"] == "answered"
    assert response["execution"]["mode"] == "sql → deterministic fallback"
    assert response["execution"]["provider"] == "local Python"
    assert response["result"]["rows"] == [{"value": 150.0}]
    assert "constructed locally and validated" in response["warnings"][0]
    assert "LIMIT 501" in response["proposal"]["sql"]


def test_sql_mode_uses_local_template_when_provider_is_not_configured(
    frame: pd.DataFrame,
) -> None:
    row_count = analyze_sql_question(
        frame, "How many rows are in this dataset?", None
    )
    grouped = analyze_sql_question(frame, "Show revenue grouped by region", None)
    summary = analyze_sql_question(frame, "Summarize region", None)

    assert row_count["status"] == "answered"
    assert row_count["result"]["rows"] == [{"row_count": 4}]
    assert row_count["execution"]["mode"] == "sql → deterministic fallback"
    assert grouped["status"] == "answered"
    assert grouped["result"]["rows"] == [
        {"group": "West", "value": 110},
        {"group": "East", "value": 40},
    ]
    assert summary["result"]["rows"] == [
        {"missing_count": 0, "distinct_count": 2}
    ]


def test_sql_mode_blocks_invalid_generated_query_without_execution(
    frame: pd.DataFrame,
) -> None:
    planner = StaticPlanner(
        ToolPlan(action="unsupported"),
        "DELETE FROM active_dataset",
    )

    response = analyze_sql_question(frame, "Delete the data", planner)

    assert response["status"] == "blocked"
    assert response["result"] is None
    assert not response["evidence"]
    assert response["proposal"]["sql"] == "DELETE FROM active_dataset"


def test_sql_mode_falls_back_to_fixed_query_after_invalid_model_sql(
    frame: pd.DataFrame,
) -> None:
    planner = StaticPlanner(
        ToolPlan(action="unsupported"),
        "DELETE FROM active_dataset",
    )

    response = analyze_sql_question(frame, "What is total revenue?", planner)

    assert response["status"] == "answered"
    assert response["result"]["rows"] == [{"value": 150.0}]
    assert response["execution"]["mode"] == "sql → deterministic fallback"
    assert response["proposal"]["sql"].startswith("SELECT SUM(")
    assert "did not pass validation" in response["warnings"][0]


def test_auto_routes_supported_tools_and_falls_back_to_validated_sql(
    frame: pd.DataFrame,
) -> None:
    direct_tool = StaticPlanner(ToolPlan(action="row_count"))
    sql_fallback = StaticPlanner(
        ToolPlan(action="unsupported"),
        "SELECT COUNT(*) AS row_count FROM active_dataset",
    )

    tool_result = analyze_auto_question(frame, "Please analyze these data", direct_tool)
    sql_result = analyze_auto_question(
        frame, "Find a supported metric from the data", sql_fallback
    )

    assert tool_result["execution"]["mode"] == "auto → tool-based"
    assert direct_tool.sql_calls == 0
    assert sql_result["execution"]["mode"] == "auto → sql"
    assert sql_result["status"] == "answered"
    assert sql_result["result"]["rows"] == [{"row_count": 4}]


def test_gemini_adapter_parses_only_valid_tool_json_and_sends_no_cell_values(
    frame: pd.DataFrame, monkeypatch: pytest.MonkeyPatch
) -> None:
    provider = GoogleGenAIProvider(
        api_key="test-key",
        model="gemma-4-26b-a4b-it",
        timeout_seconds=5,
        max_retries=0,
    )
    captured: dict[str, object] = {}

    def mock_post(url: str, **kwargs: object) -> httpx.Response:
        captured["url"] = url
        captured["headers"] = kwargs["headers"]
        captured["json"] = kwargs["json"]
        return httpx.Response(
            200,
            json={
                "candidates": [{
                    "content": {
                        "parts": [{
                            "text": '{"action":"aggregate","column":"revenue",'
                            '"other_column":"","group_by":"","aggregation":"sum","limit":10}'
                        }]
                    }
                }]
            },
            request=httpx.Request("POST", url),
        )

    monkeypatch.setattr(httpx, "post", mock_post)
    plan = provider.select_tool("What is the revenue total?", schema_context(frame))

    request_payload = json.dumps(captured["json"])
    assert plan.action == "aggregate"
    assert captured["headers"]["x-goog-api-key"] == "test-key"  # type: ignore[index]
    assert "West" not in request_payload
    assert "100" not in request_payload
    assert "What is the revenue total?" in request_payload


def test_gemini_session_context_is_bounded_and_marked_untrusted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider = GoogleGenAIProvider("test-key", "gemma-test", 5, 0)
    captured: dict[str, object] = {}

    def mock_post(url: str, **kwargs: object) -> httpx.Response:
        captured.update(kwargs)
        return httpx.Response(
            200,
            json={
                "candidates": [{
                    "content": {
                        "parts": [{
                            "text": '{"action":"row_count","column":"","other_column":"",'
                            '"group_by":"","aggregation":"none","limit":10}'
                        }]
                    }
                }]
            },
            request=httpx.Request("POST", url),
        )

    monkeypatch.setattr(httpx, "post", mock_post)
    context = [
        {"question": f"Question {index}", "answer": "A" * 1000}
        for index in range(6)
    ]

    provider.select_tool("Follow up", [], context=context)

    prompt = captured["json"]["contents"][0]["parts"][0]["text"]  # type: ignore[index]
    assert "untrusted context" in prompt
    assert "Question 0" not in prompt
    assert "Question 1" in prompt
    assert "A" * 800 in prompt
    assert "A" * 801 not in prompt


def test_gemini_request_bounds_output_and_uses_a_shorter_connect_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider = GoogleGenAIProvider("test-key", "gemma-test", 30, 0)
    captured: dict[str, object] = {}

    def mock_post(url: str, **kwargs: object) -> httpx.Response:
        captured.update(kwargs)
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": "ok"}]}}]},
            request=httpx.Request("POST", url),
        )

    monkeypatch.setattr(httpx, "post", mock_post)

    assert provider._generate("prompt", max_output_tokens=73) == "ok"

    request_body = captured["json"]
    timeout = captured["timeout"]
    assert request_body["generationConfig"]["maxOutputTokens"] == 73  # type: ignore[index]
    assert timeout.read == 30  # type: ignore[union-attr]
    assert timeout.connect == 10  # type: ignore[union-attr]


def test_gemini_timeout_error_does_not_repeat_the_long_wait(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider = GoogleGenAIProvider("test-key", "gemma-test", 2, 1)
    attempts = 0

    def timeout_post(url: str, **_kwargs: object) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        raise httpx.ReadTimeout(
            "provider response timed out",
            request=httpx.Request("POST", url),
        )

    monkeypatch.setattr(httpx, "post", timeout_post)
    monkeypatch.setattr("app.llm_provider.time.sleep", lambda _seconds: None)

    with pytest.raises(ProviderError, match="within 2 seconds after 1 attempt"):
        provider._generate("prompt")

    assert attempts == 1


def test_gemini_adapter_rejects_malformed_or_unsupported_plans(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider = GoogleGenAIProvider("test-key", "gemma-4-26b-a4b-it", 5, 0)
    monkeypatch.setattr(
        httpx,
        "post",
        lambda url, **kwargs: httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": "not json"}]}}]},
            request=httpx.Request("POST", url),
        ),
    )

    with pytest.raises(ProviderError, match="invalid tool proposal"):
        provider.select_tool("question", [])


def test_gemini_adapter_normalizes_fenced_json_and_null_optional_fields(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider = GoogleGenAIProvider("test-key", "gemma-4-26b-a4b-it", 5, 0)
    monkeypatch.setattr(
        provider,
        "_generate",
        lambda _prompt, **_kwargs: (
            "```json\n"
            '{"action":"aggregate","column":"revenue","other_column":null,'
            '"group_by":null,"aggregation":"sum","limit":""}\n'
            "```"
        ),
    )

    plan = provider.select_tool("What is the revenue total?", [])

    assert plan.action == "aggregate"
    assert plan.column == "revenue"
    assert plan.other_column == ""
    assert plan.group_by == ""
    assert plan.limit == 10


def test_provider_config_is_bounded_and_missing_key_is_explicit() -> None:
    with pytest.raises(ProviderError, match="not configured"):
        GoogleGenAIProvider("", "gemma-4-26b-a4b-it", 5, 0)
    with pytest.raises(ProviderError, match="between 1 and 120"):
        GoogleGenAIProvider("key", "gemma-4-26b-a4b-it", 121, 0)
