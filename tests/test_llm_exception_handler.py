from unittest.mock import AsyncMock

import httpx2
import pytest
from fastapi.testclient import TestClient
from openai import APIConnectionError, APITimeoutError, InternalServerError, RateLimitError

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
