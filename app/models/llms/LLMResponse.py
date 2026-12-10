from openai.types.responses import ResponseOutputItem
from pydantic import BaseModel, Field

from app.dto.tools.ToolCall import ToolCall
from app.models.metrics.TokenUsage import TokenUsage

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
- tool_calls: Function calls requested by the model for the agent to execute.
"""
class LLMResponse(BaseModel):
    id: str
    model: str
    status: str | None

    output_text: str
    output_items: list[ResponseOutputItem]

    usage: TokenUsage | None
    execution_time: float = Field(default=0.0, ge=0)

    incomplete_reason: str | None = None

    tool_calls: list[ToolCall] = Field(default_factory=list)
