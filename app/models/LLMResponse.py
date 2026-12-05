from openai.types.responses import ResponseOutputItem
from pydantic import BaseModel,Field 

from app.models.TokenUsage import TokenUsage
from app.dto.tools.ToolCall import ToolCall

"""
LLMResponse is a Pydantic model that represents the response from the LLM (Language Model). It
contains several fields:
- id: A unique identifier for the response.
- model: The model used to generate the response.
- status: The status of the response.
- output_text: The text output of the response.
- output_items: A list of items in the response.
- usage: The token usage information for the response.
- incomplete_reason: The reason for the response being incomplete.
- tool_calls: The list of tools requested by the agent for next iteration.
"""
class LLMResponse(BaseModel):
    id: str
    model: str
    status: str | None

    output_text: str
    output_items: list[ResponseOutputItem]

    usage: TokenUsage | None

    incomplete_reason: str | None = None

    tool_calls: list[ToolCall] = Field(
        default_factory=list
    )
