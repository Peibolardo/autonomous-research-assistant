from urllib import response

from openai import AsyncOpenAI
import logging
from app.models import LLMRequest, LLMResponse, TokenUsage

class OpenAIClient:

    def __init__(self, client: AsyncOpenAI):
        self.logger = logging.getLogger(__name__)
        # Initialize the OpenAI client with the necessary configuration.
        self.client = client

    async def generate(self, request: LLMRequest,) -> LLMResponse:

        response = await self.client.responses.create(
            model=request.config.model,
            instructions=request.config.system_prompt,
            input=request.input,
            max_output_tokens=request.config.max_output_tokens,
            reasoning={
                "effort": request.config.reasoning_effort
            },
            store=False,
            include=["reasoning.encrypted_content"],
        )

        token_usage = None

        if response.usage is not None:

            token_usage = TokenUsage(
                input_tokens=response.usage.input_tokens,
                output_tokens=response.usage.output_tokens,
                total_tokens=response.usage.total_tokens,
                reasoning_tokens=(
                    response.usage.output_tokens_details.reasoning_tokens
                ),
                cached_tokens=(
                    response.usage.input_tokens_details.cached_tokens
                ),
    )

        # Map OpenAI response to LLMResponse
        llm_response = LLMResponse(
            id=response.id,
            model=response.model,
            status=response.status,
            output_text=response.output_text,
            output_items=response.output,
            usage=token_usage,
            incomplete_reason=(
                response.incomplete_details.reason
                if response.incomplete_details is not None
                else None
            ),
        )

        return llm_response