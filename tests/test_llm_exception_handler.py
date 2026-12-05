from unittest.mock import AsyncMock

import httpx2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from openai import APIConnectionError, APITimeoutError, InternalServerError, RateLimitError
from openai.types.responses import Response, ResponseFunctionToolCall

from app.exceptions.custom_exceptions.LLMExceptions import LLMError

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


@pytest.mark.parametrize("status", ["failed", "incomplete"])
def test_agent_returns_bad_gateway_for_unsuccessful_model_status(
    agent_client: TestClient,
    create_response: AsyncMock,
    completed_response: Response,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    status: str,
) -> None:
    app = agent_client.app
    assert isinstance(app, FastAPI)
    execute_tool = AsyncMock()
    monkeypatch.setattr(app.state.tool_executor, "execute_tool", execute_tool)
    tool_call = ResponseFunctionToolCall(
        id="fc_failed", type="function_call", call_id="failed", name="calculator", arguments="{}"
    )
    create_response.return_value = completed_response.model_copy(
        update={"status": status, "output": [tool_call]}
    )

    response = agent_client.post("/agent/run", json={"message": "Hello"})

    assert response.status_code == 502
    assert response.json() == {"error": f"LLM response status: {status}"}
    assert f"status={status}" in caplog.text
    create_response.assert_awaited_once()
    execute_tool.assert_not_awaited()
