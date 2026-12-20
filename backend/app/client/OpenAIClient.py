import logging
from time import perf_counter

from openai import APIConnectionError, APIError, AsyncOpenAI, RateLimitError
from openai.types.responses import ResponseTextConfigParam

from app.dto.llms.LLMRequest import LLMRequest
from app.dto.llms.LLMResponse import LLMResponse
from app.dto.metrics.TokenUsage import TokenUsage
from app.exceptions.custom_exceptions.LLMExceptions import (
    LLMConnectionError,
    LLMProviderError,
    LLMRateLimitError,
)
from app.mappers.ToolMappers import ToolMappers


class OpenAIClient:
    # Initialize the module logger and keep the injected AsyncOpenAI client.
    # The application lifespan owns SDK client setup and shutdown.
    def __init__(self, client: AsyncOpenAI):
        self.logger = logging.getLogger(__name__)
        self.client = client

    """
    Function that sends one asynchronous request to the OpenAI Responses API.

    Sends the input items, tool definitions, and output token limit for this invocation.
    Uses invocation-specific instructions when supplied and the model configuration otherwise.
    Takes reasoning effort from the model configuration.
    Requests structured output when the invocation supplies a JSON schema.
    Uses store=False for caller-managed context and requests encrypted reasoning
    content so the caller can carry reasoning items into a later request.

    Returns generated text, original output items, requested tool calls, and response metadata.
    Token usage and the incomplete reason are included when the API supplies them.
    Execution time measures the awaited SDK call in seconds.
    """
    async def generate(self, request: LLMRequest) -> LLMResponse:
        try:

            self.logger.info("Starting LLM invocation | model=%s | reasoning_effort=%s", request.config.model, request.config.reasoning_effort)

            text: ResponseTextConfigParam = {
                "format": request.specific_response_format or {"type": "text"},
            }
            start_time = perf_counter()
            response = await self.client.responses.create(
                model=request.config.model,
                instructions=(
                    request.specific_system_prompt
                    if request.specific_system_prompt is not None
                    else request.config.system_prompt
                ),
                input=request.input,
                max_output_tokens=request.max_output_tokens,
                reasoning={"effort": request.config.reasoning_effort},
                tools=request.tools,
                # Encrypted reasoning can be reused when storage is disabled.
                store=False,
                include=["reasoning.encrypted_content"],
                text=text,
            )

            execution_time = perf_counter() - start_time

            token_usage = None

            if response.usage is not None:
                token_usage = TokenUsage(
                    input_tokens=response.usage.input_tokens,
                    output_tokens=response.usage.output_tokens,
                    total_tokens=response.usage.total_tokens,
                    reasoning_tokens=response.usage.output_tokens_details.reasoning_tokens,
                    cached_tokens=response.usage.input_tokens_details.cached_tokens,
                )

            # Preserve the original output items for callers that need them in the next request.
            llm_response = LLMResponse(
                id=response.id,
                model=response.model,
                status=response.status,
                output_text=response.output_text,
                output_items=response.output,
                usage=token_usage,
                execution_time=execution_time,
                incomplete_reason=(
                    response.incomplete_details.reason
                    if response.incomplete_details is not None
                    else None
                ),
                tool_calls=ToolMappers.map_tool_calls(response.output),
            )

            self.logger.info(
                "LLM invocation finished | model=%s | status=%s | duration=%.2fs | total_tokens=%s",
                llm_response.model,
                llm_response.status,
                execution_time,
                (llm_response.usage.total_tokens if llm_response.usage is not None else None),
            )

            return llm_response

        except RateLimitError as exc:
            self.logger.warning("LLM rate limit or quota exceeded")
            raise LLMRateLimitError("LLM rate limit or quota exceeded") from exc

        except APIConnectionError as exc:
            self.logger.error("LLM connection failed")
            raise LLMConnectionError("Unable to connect to the LLM provider") from exc

        except APIError as exc:
            self.logger.error("LLM provider request failed")
            raise LLMProviderError("LLM provider request failed") from exc
