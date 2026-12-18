from asyncio import run
from types import SimpleNamespace
from typing import cast
from unittest.mock import AsyncMock

import httpx2
import pytest
from openai import APIConnectionError, APIError, APITimeoutError, AsyncOpenAI, RateLimitError
from openai.types.responses import Response, ResponseReasoningItem
from openai.types.responses.response import IncompleteDetails

from app.client.OpenAIClient import OpenAIClient
from app.config.ModelConfig import ModelConfig
from app.dto.llms.LLMRequest import LLMRequest
from app.dto.metrics.TokenUsage import TokenUsage
from app.exceptions.custom_exceptions.LLMExceptions import (
    LLMConnectionError,
    LLMError,
    LLMProviderError,
    LLMRateLimitError,
)


@pytest.fixture
def llm_client(sdk_client: SimpleNamespace) -> OpenAIClient:
    return OpenAIClient(cast(AsyncOpenAI, sdk_client))


@pytest.fixture
def llm_request() -> LLMRequest:
    return LLMRequest(
        config=ModelConfig.model_validate(
            {
                "OPENAI_MODEL": "gpt-6-luna",
                "SYSTEM_PROMPT": "Summarize the findings.",
                "MAX_OUTPUT_TOKENS": 256,
                "REASONING_EFFORT": "low",
            }
        ),
        input=[{"role": "user", "content": "Summarize this."}],
        max_output_tokens=128,
    )


def test_generate_maps_response_and_forwards_parameters(
    llm_client: OpenAIClient,
    llm_request: LLMRequest,
    create_response: AsyncMock,
    completed_response: Response,
) -> None:
    create_response.return_value = completed_response

    result = run(llm_client.generate(llm_request))

    assert llm_request.config.max_output_tokens == 256
    assert result.id == "resp_test"
    assert result.model == "gpt-6-luna"
    assert result.status == "completed"
    assert result.output_text == "Test answer"
    assert result.incomplete_reason is None
    assert result.usage == TokenUsage(
        input_tokens=20, output_tokens=12, total_tokens=32, reasoning_tokens=4, cached_tokens=8
    )
    assert result.output_items == completed_response.output
    reasoning_item = result.output_items[0]
    assert isinstance(reasoning_item, ResponseReasoningItem)
    assert reasoning_item.encrypted_content == "encrypted-context"

    create_response.assert_awaited_once_with(
        model="gpt-6-luna",
        instructions="Summarize the findings.",
        input=[{"role": "user", "content": "Summarize this."}],
        max_output_tokens=128,
        reasoning={"effort": "low"},
        tools=[],
        store=False,
        include=["reasoning.encrypted_content"],
        text={"format": {"type": "text"}},
    )


def test_generate_without_usage(
    llm_client: OpenAIClient,
    llm_request: LLMRequest,
    create_response: AsyncMock,
    completed_response: Response,
) -> None:
    completed_response.usage = None
    create_response.return_value = completed_response

    result = run(llm_client.generate(llm_request))

    assert result.status == "completed"
    assert result.output_text == "Test answer"
    assert result.usage is None


def test_generate_incomplete(
    llm_client: OpenAIClient,
    llm_request: LLMRequest,
    create_response: AsyncMock,
    completed_response: Response,
) -> None:
    completed_response.status = "incomplete"
    completed_response.incomplete_details = IncompleteDetails(reason="max_output_tokens")
    create_response.return_value = completed_response

    result = run(llm_client.generate(llm_request))

    assert result.status == "incomplete"
    assert result.incomplete_reason == "max_output_tokens"
    assert result.output_text == "Test answer"


provider_request = httpx2.Request("POST", "https://api.openai.com/v1/responses")


@pytest.mark.parametrize(
    ("error", "expected_type", "message"),
    [
        pytest.param(
            RateLimitError(
                "Provider details",
                response=httpx2.Response(429, request=provider_request),
                body=None,
            ),
            LLMRateLimitError,
            "LLM rate limit or quota exceeded",
            id="rate-limit",
        ),
        pytest.param(
            APIConnectionError(request=provider_request),
            LLMConnectionError,
            "Unable to connect to the LLM provider",
            id="connection",
        ),
        pytest.param(
            APITimeoutError(request=provider_request),
            LLMConnectionError,
            "Unable to connect to the LLM provider",
            id="timeout",
        ),
        pytest.param(
            APIError("Provider details", provider_request, body=None),
            LLMProviderError,
            "LLM provider request failed",
            id="provider",
        ),
    ],
)
def test_generate_translates_provider_errors(
    llm_client: OpenAIClient,
    llm_request: LLMRequest,
    create_response: AsyncMock,
    error: APIError,
    expected_type: type[LLMError],
    message: str,
) -> None:
    create_response.side_effect = error

    with pytest.raises(expected_type) as caught:
        run(llm_client.generate(llm_request))

    assert str(caught.value) == message
    assert caught.value.__cause__ is error
    create_response.assert_awaited_once()
