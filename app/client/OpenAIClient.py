from openai import AsyncOpenAI

from app.models import LLMRequest, LLMResponse

class OpenAIClient:

    def __init__(self):

        # Initialize the OpenAI client with the necessary configuration.
        self.client = AsyncOpenAI()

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

        # Map OpenAI response to LLMResponse

        return llm_response