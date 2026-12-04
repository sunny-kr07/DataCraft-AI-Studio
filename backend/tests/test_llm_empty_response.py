"""Empty / reasoning-only Gemini responses get specific, safe errors."""

import json
import logging

import httpx
import pytest

from app.llm_provider import (
    INSIGHT_EXPLANATION_MAX_OUTPUT_TOKENS,
    INSIGHT_FOLLOWUP_MAX_OUTPUT_TOKENS,
    SQL_DRAFT_MAX_OUTPUT_TOKENS,
    TOOL_PLAN_MAX_OUTPUT_TOKENS,
    GoogleGenAIProvider,
    ProviderError,
)

SECRET_PROMPT = "super-secret-prompt-text"


def _provider() -> GoogleGenAIProvider:
    return GoogleGenAIProvider("test-key-do-not-log", "gemma-test", 10, 0)


def _respond(monkeypatch: pytest.MonkeyPatch, body: dict) -> None:
    def mock_post(url: str, **_kwargs: object) -> httpx.Response:
        return httpx.Response(200, json=body, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", mock_post)


def _logged_event(caplog: pytest.LogCaptureFixture) -> dict:
    records = [r for r in caplog.records if r.name == "app.llm_provider"]
    assert len(records) == 1
    return json.loads(records[0].getMessage())


def test_reasoning_only_response_that_hit_the_token_limit_is_explained(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.WARNING, logger="app.llm_provider")
    _respond(
        monkeypatch,
        {
            "candidates": [
                {
                    "finishReason": "MAX_TOKENS",
                    "content": {
                        "parts": [{"text": "hidden reasoning", "thought": True}]
                    },
                }
            ],
            "usageMetadata": {
                "promptTokenCount": 900,
                "candidatesTokenCount": 0,
                "thoughtsTokenCount": 2047,
            },
        },
    )

    with pytest.raises(ProviderError, match="reached its output limit"):
        _provider()._generate(SECRET_PROMPT)

    event = _logged_event(caplog)
    assert event == {
        "event": "llm_empty_response",
        "finish_reason": "MAX_TOKENS",
        "block_reason": None,
        "has_candidates": True,
        "thoughts_tokens": 2047,
        "answer_tokens": 0,
        "prompt_tokens": 900,
    }
    assert "hidden reasoning" not in caplog.text
    assert SECRET_PROMPT not in caplog.text
    assert "test-key-do-not-log" not in caplog.text


def test_max_tokens_with_no_parts_at_all_is_also_explained(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _respond(
        monkeypatch,
        {"candidates": [{"finishReason": "MAX_TOKENS", "content": {"role": "model"}}]},
    )

    with pytest.raises(ProviderError, match="reached its output limit"):
        _provider()._generate("prompt")


@pytest.mark.parametrize(
    "body",
    [
        {"promptFeedback": {"blockReason": "SAFETY"}},
        {"candidates": [{"finishReason": "SAFETY"}]},
        {"candidates": [{"finishReason": "PROHIBITED_CONTENT"}]},
    ],
)
def test_blocked_responses_say_the_provider_declined(
    monkeypatch: pytest.MonkeyPatch, body: dict
) -> None:
    _respond(monkeypatch, body)

    with pytest.raises(ProviderError, match="declined to answer"):
        _provider()._generate("prompt")


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"candidates": []},
        {"candidates": [None]},
        {"candidates": [{"finishReason": "STOP", "content": {"parts": []}}]},
        {"candidates": [{"finishReason": "OTHER"}], "usageMetadata": "oops"},
        {"candidates": "not-a-list"},
    ],
)
def test_other_empty_responses_get_a_generic_message_and_never_crash(
    monkeypatch: pytest.MonkeyPatch, body: dict
) -> None:
    _respond(monkeypatch, body)

    with pytest.raises(ProviderError, match="returned an empty response"):
        _provider()._generate("prompt")


def test_error_messages_no_longer_claim_a_tool_proposal_for_every_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _respond(monkeypatch, {"candidates": [{"finishReason": "STOP"}]})

    with pytest.raises(ProviderError) as raised:
        _provider().explain_business_insights(
            [{"id": "a", "evidence_ids": ["a:1"], "title": "t", "summary": "s"}]
        )

    assert "tool proposal" not in str(raised.value)


def test_log_fields_are_bounded_and_type_checked(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.WARNING, logger="app.llm_provider")
    _respond(
        monkeypatch,
        {
            "candidates": [{"finishReason": "X" * 500}],
            "usageMetadata": {"thoughtsTokenCount": "lots", "promptTokenCount": True},
        },
    )

    with pytest.raises(ProviderError):
        _provider()._generate("prompt")

    event = _logged_event(caplog)
    assert event["finish_reason"] == "X" * 40
    assert event["thoughts_tokens"] is None
    assert event["prompt_tokens"] is None


def test_successful_responses_are_unchanged_and_not_logged(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.WARNING, logger="app.llm_provider")
    _respond(
        monkeypatch,
        {
            "candidates": [
                {
                    "finishReason": "STOP",
                    "content": {
                        "parts": [
                            {"text": "thinking...", "thought": True},
                            {"text": '{"ok": true}'},
                        ]
                    },
                }
            ]
        },
    )

    assert _provider()._generate("prompt") == '{"ok": true}'
    assert caplog.records == []


def test_each_call_type_leaves_headroom_for_model_reasoning() -> None:
    # Gemma spends tokens thinking before it answers; a trivial 5-token reply
    # already used 73 reasoning tokens in a live check.
    assert TOOL_PLAN_MAX_OUTPUT_TOKENS >= 1024
    assert SQL_DRAFT_MAX_OUTPUT_TOKENS >= 2048
    assert INSIGHT_FOLLOWUP_MAX_OUTPUT_TOKENS >= 2048
    assert INSIGHT_EXPLANATION_MAX_OUTPUT_TOKENS >= 8192


@pytest.mark.parametrize(
    ("method", "args", "expected"),
    [
        ("select_tool", ("q", []), TOOL_PLAN_MAX_OUTPUT_TOKENS),
        ("draft_sql", ("q", []), SQL_DRAFT_MAX_OUTPUT_TOKENS),
        (
            "explain_business_insights",
            ([{"id": "a", "evidence_ids": ["a:1"]}],),
            INSIGHT_EXPLANATION_MAX_OUTPUT_TOKENS,
        ),
        (
            "answer_business_insight_followup",
            ("q", [{"id": "a", "evidence_ids": ["a:1"]}]),
            INSIGHT_FOLLOWUP_MAX_OUTPUT_TOKENS,
        ),
    ],
)
def test_adapter_methods_request_their_configured_budget(
    monkeypatch: pytest.MonkeyPatch, method: str, args: tuple, expected: int
) -> None:
    captured: dict = {}

    def mock_post(url: str, **kwargs: object) -> httpx.Response:
        captured.update(kwargs)
        return httpx.Response(
            200,
            json={"candidates": [{"finishReason": "STOP"}]},
            request=httpx.Request("POST", url),
        )

    monkeypatch.setattr(httpx, "post", mock_post)

    with pytest.raises(ProviderError):
        getattr(_provider(), method)(*args)

    assert captured["json"]["generationConfig"]["maxOutputTokens"] == expected
