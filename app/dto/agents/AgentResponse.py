from pydantic import BaseModel

from app.models.TokenUsage import TokenUsage

"""
DTO class to receive the response from the LLMClient to the API. It contains several fields:
- id: A unique identifier for the response.
- model: The model used to generate the response.
- status: The status of the response.
- content: The text content of the response.
- usage: The token usage information for the response.
- incomplete_reason: The reason for the response being incomplete.
"""
class AgentResponse(BaseModel):
    id: str
    model: str
    status: str | None
    content: str
    usage: TokenUsage | None
    incomplete_reason: str | None = None
