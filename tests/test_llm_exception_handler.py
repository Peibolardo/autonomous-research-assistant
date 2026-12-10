import asyncio
from unittest.mock import AsyncMock

import httpx2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from openai import APIConnectionError, APITimeoutError, InternalServerError, RateLimitError
from openai.types.responses import Response, ResponseFunctionToolCall
from openai.types.responses.response import IncompleteDetails

from app.exceptions.custom_exceptions.LLMExceptions import LLMError
from app.infraestructure.TokenEstimator import TokenEstimator

provider_request = httpx2.Request("POST", "https://api.openai.com/v1/responses")


@pytest.mark.parametrize(
    ("error", "status_code", "message"),
    [
        (
            RateLimitError(
                "Provider details",
                response=httpx2.Response(429, request=provider_request),
                body=None,
            ),
            429,
            "LLM rate limit or quota exceeded",
        ),
        (
            APIConnectionError(request=provider_request),
            503,
            "Unable to connect to the LLM provider",
        ),
        (
            APITimeoutError(request=provider_request),
            503,
            "Unable to connect to the LLM provider",
        ),
        (
            InternalServerError(
                "Provider details",
                response=httpx2.Response(500, request=provider_request),
                body=None,
            ),
            502,
            "LLM provider request failed",
        ),
        (LLMError("Unexpected LLM error"), 500, "Unexpected LLM error"),
    ],
)
def test_agent_returns_llm_error(
    agent_client: TestClient,
    create_response: AsyncMock,
    error: Exception,
    status_code: int,
    message: str,
) -> None:
    create_response.side_effect = error

    response = agent_client.post("/agent/run", json={"message": "Hello"})

    assert response.status_code == status_code
    assert response.json() == {"error": message}
    create_response.assert_awaited_once()


@pytest.mark.parametrize(
    ("status", "reason"),
    [
        ("failed", None),
        ("failed", "max_output_tokens"),
        ("incomplete", None),
        ("incomplete", "content_filter"),
    ],
)
def test_agent_returns_bad_gateway_for_unsuccessful_model_status(
    agent_client: TestClient,
    create_response: AsyncMock,
    completed_response: Response,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    status: str,
    reason: str | None,
) -> None:
    app = agent_client.app
    assert isinstance(app, FastAPI)
    execute_tool = AsyncMock()
    monkeypatch.setattr(app.state.tool_executor, "execute_tool", execute_tool)
    tool_call = ResponseFunctionToolCall(
        id="fc_failed", type="function_call", call_id="failed", name="calculator", arguments="{}"
    )
    create_response.return_value = completed_response.model_copy(
        update={
            "status": status,
            "output": [tool_call],
            "incomplete_details": IncompleteDetails.model_validate({"reason": reason}),
        }
    )

    response = agent_client.post("/agent/run", json={"message": "Hello"})

    assert response.status_code == 502
    assert response.json() == {"error": f"LLM response status: {status}"}
    assert f"status={status}" in caplog.text
    create_response.assert_awaited_once()
    execute_tool.assert_not_awaited()


@pytest.mark.parametrize(
    ("setting", "limit", "expected_status", "error"),
    [
        ("max_tool_calls", 1, 200, None),
        ("max_total_tokens", 32, 422, "No remaining token budget."),
        ("max_total_tokens", 31, 422, "Maximum token budget exceeded."),
    ],
)
def test_agent_handles_a_budget_that_blocks_tools(
    agent_client: TestClient,
    create_response: AsyncMock,
    completed_response: Response,
    monkeypatch: pytest.MonkeyPatch,
    setting: str,
    limit: int,
    expected_status: int,
    error: str | None,
) -> None:
    app = agent_client.app
    assert isinstance(app, FastAPI)
    monkeypatch.setattr(app.state.agent_config, setting, limit)
    if setting == "max_total_tokens":
        monkeypatch.setattr(app.state.agent_config, "synthesis_token_budget", 1)
        monkeypatch.setattr(app.state.agent_config, "input_safety_margin", 0)
        monkeypatch.setattr(TokenEstimator, "estimate_request_tokens", lambda *_: 1)
    execute_tool = AsyncMock()
    monkeypatch.setattr(app.state.tool_executor, "execute_tool", execute_tool)
    calls = [
        ResponseFunctionToolCall(
            type="function_call",
            call_id=f"call_{number}",
            name="calculator",
            arguments='{"expression":"2+2"}',
        )
        for number in range(2)
    ]
    create_response.side_effect = [
        completed_response.model_copy(update={"output": calls}),
        completed_response,
    ]

    response = agent_client.post("/agent/run", json={"message": "Run two calculations."})

    assert response.status_code == expected_status
    if expected_status == 200:
        assert response.json()["status"] == "partial"
        assert response.json()["termination_reason"] == "tool_call_limit"
        assert create_response.await_count == 2
        assert create_response.await_args_list[-1].kwargs["tools"] == []
    else:
        assert response.json() == {"error": error}
        create_response.assert_awaited_once()
    execute_tool.assert_not_awaited()


def test_agent_returns_gateway_timeout_when_the_run_deadline_expires(
    agent_client: TestClient,
    create_response: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    app = agent_client.app
    assert isinstance(app, FastAPI)
    monkeypatch.setattr(app.state.agent_config, "timeout_seconds", 0.05)

    async def wait_for_response(**kwargs: object) -> None:
        await asyncio.Event().wait()

    create_response.side_effect = wait_for_response

    response = agent_client.post("/agent/run", json={"message": "Hello"})

    assert response.status_code == 504
    assert response.json() == {"error": "Agent execution timed out."}
    assert "Agent execution timed out at iteration 1" in caplog.text
    create_response.assert_awaited_once()


def test_underlying_timeout_is_not_reported_as_an_agent_deadline(
    agent_client: TestClient, create_response: AsyncMock
) -> None:
    timeout = TimeoutError("Underlying operation timed out")
    create_response.side_effect = timeout

    with pytest.raises(TimeoutError) as error:
        agent_client.post("/agent/run", json={"message": "Hello"})

    assert error.value is timeout
