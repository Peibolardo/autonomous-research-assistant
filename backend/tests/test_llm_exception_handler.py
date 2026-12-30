import asyncio
from unittest.mock import AsyncMock

import httpx2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from openai import APIConnectionError, APITimeoutError, InternalServerError, RateLimitError
from openai.types.responses import Response, ResponseFunctionToolCall
from openai.types.responses.response import IncompleteDetails
from stream_support import done_payload, error_payload, stream_events, synthesis_response

from app.exceptions.custom_exceptions.LLMExceptions import LLMError
from app.infraestructure.TokenEstimator import TokenEstimator
from app.tools.ToolExecutor import ToolExecutor

provider_request = httpx2.Request("POST", "https://api.openai.com/v1/responses")


@pytest.mark.parametrize(
    ("error", "error_code", "message"),
    [
        (
            RateLimitError(
                "Provider details",
                response=httpx2.Response(429, request=provider_request),
                body=None,
            ),
            "rate_limit",
            "LLM rate limit or quota exceeded",
        ),
        (
            APIConnectionError(request=provider_request),
            "connection",
            "Unable to connect to the LLM provider",
        ),
        (
            APITimeoutError(request=provider_request),
            "connection",
            "Unable to connect to the LLM provider",
        ),
        (
            InternalServerError(
                "Provider details",
                response=httpx2.Response(500, request=provider_request),
                body=None,
            ),
            "provider",
            "LLM provider request failed",
        ),
        (LLMError("Unexpected LLM error"), None, "Unexpected LLM error"),
    ],
)
def test_agent_returns_llm_error(
    agent_client: TestClient,
    create_response: AsyncMock,
    error: Exception,
    error_code: str | None,
    message: str,
) -> None:
    create_response.side_effect = error

    response = agent_client.post("/agent/run", json={"message": "Hello"})

    terminal = error_payload(response)
    assert terminal["error"] == message
    assert terminal["termination_reason"] == "llm_failure"
    failure_codes = [
        item["error_code"] for item in stream_events(response) if item["type"] == "llm_error"
    ]
    assert failure_codes == ([error_code] if error_code else [])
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
def test_agent_stream_reports_unsuccessful_model_status(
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
    monkeypatch.setattr(ToolExecutor, "execute_tool", execute_tool)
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

    terminal = error_payload(response)
    assert terminal["error"] == f"LLM response status: {status}"
    assert terminal["termination_reason"] == "llm_failure"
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
    execute_tool = AsyncMock(wraps=app.state.tool_executor.execute_tool)
    monkeypatch.setattr(ToolExecutor, "execute_tool", execute_tool)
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
        synthesis_response(completed_response),
    ]

    response = agent_client.post("/agent/run", json={"message": "Run two calculations."})

    if expected_status == 200:
        assert done_payload(response)["status"] == "partial"
        assert done_payload(response)["termination_reason"] == "tool_call_limit"
        assert create_response.await_count == 2
        assert create_response.await_args_list[-1].kwargs["tools"] == []
        execute_tool.assert_awaited_once()
        assert execute_tool.await_args_list[0].args[0].call_id == "call_0"
    else:
        terminal = error_payload(response)
        assert terminal["error"] == error
        assert terminal["termination_reason"] == "token_limit"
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

    terminal = error_payload(response)
    assert terminal["error"] == "Agent execution timed out."
    assert terminal["termination_reason"] == "timeout"
    assert "Agent execution timed out at iteration 1" in caplog.text
    create_response.assert_awaited_once()


def test_underlying_timeout_is_not_reported_as_an_agent_deadline(
    agent_client: TestClient, create_response: AsyncMock
) -> None:
    timeout = TimeoutError("Underlying operation timed out")
    create_response.side_effect = timeout

    response = agent_client.post("/agent/run", json={"message": "Hello"})

    terminal = error_payload(response)
    assert terminal["error"] == "Agent execution failed."
    assert terminal["termination_reason"] is None
