from openai.types.responses import (
    FunctionToolParam,
    ResponseFormatTextJSONSchemaConfigParam,
    ResponseInputParam,
)
from pydantic import BaseModel, Field

from app.config.ModelConfig import ModelConfig

"""
Represent one model invocation in the agent loop.

- config: Model settings used to build the provider request.
- input: Ordered Responses API input items. The first call starts with the user
  message. Follow-up calls can replay prior model output, including reasoning items,
  and append tool results so the model can continue.
- tools: Function definitions the model can request, including their parameter schemas.
  Defaults to an empty list.
- max_output_tokens: Output token limit calculated for this invocation.
- specific_system_prompt: Optional system instructions for this invocation.
- specific_response_format: Optional JSON schema for structured output. Defaults to plain text.
"""
class LLMRequest(BaseModel):

    config: ModelConfig

    # Input items accepted by the OpenAI API may include text, images, or other
    # supported data types.
    input: ResponseInputParam

    tools: list[FunctionToolParam] = Field(
        default_factory=list
    )

    max_output_tokens: int

    specific_system_prompt: str | None = None

    specific_response_format: ResponseFormatTextJSONSchemaConfigParam | None = None
